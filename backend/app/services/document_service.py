"""Document PDF rendering, Storage persistence, on-demand download, and WhatsApp share service."""

import base64
from datetime import datetime, timezone
import logging
import re
import time
import uuid
from typing import Any
from urllib.parse import quote
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.deps import OrgContext
from app.document_engine.html_renderer import get_paper_dimensions, render_document_html
from app.models.entities import DocumentFile, DocumentShare
from app.pdf.playwright_renderer import PDFRenderError, PDFRenderTimeoutError, render_html_to_pdf
from app.repositories.base import write_audit_log
from app.repositories.document_repo import DocumentFileRepository, InvoiceRepository, QuotationRepository
from app.repositories.org_repo import OrgRepository
from app.repositories.template_repo import TemplateRepository
from app.storage.driver import StorageDriver, get_storage_driver

logger = logging.getLogger(__name__)

DUPLICATE_MARKUP = """<style>
  .billcraft-copy-mark { position: fixed; top: 8mm; right: 8mm; z-index: 9999;
    padding: 2mm 5mm; border: 1.2pt solid #1e3a8a; border-radius: 2mm;
    background: #ffffff; color: #1e3a8a; font: 800 12pt/1.1 Arial, sans-serif;
    letter-spacing: 1.5pt; }
</style>
<div class="billcraft-copy-mark">DUPLICATE</div>"""


def apply_duplicate_mark(html_content: str) -> str:
    """Add a print-visible duplicate mark without changing document content."""
    return html_content.replace("</body>", f"{DUPLICATE_MARKUP}</body>")

_storage_instance: StorageDriver | None = None
_FILE_REF_RE = re.compile(r"/api/v1/files/([a-fA-F0-9-]{36})")


def get_storage() -> StorageDriver:
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = get_storage_driver()
    return _storage_instance


def reset_storage_cache() -> None:
    global _storage_instance
    _storage_instance = None


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def collect_attachment_data_uris(
    db: Session,
    organization_id: uuid.UUID,
    snapshot: dict[str, Any] | None,
    document_elements: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Hydrates org-scoped /api/v1/files/{id} image references into inline data URIs for Playwright PDF rendering."""
    candidate_ids: set[str] = set()

    def _scan(node: Any) -> None:
        if isinstance(node, str):
            for m in _FILE_REF_RE.finditer(node):
                candidate_ids.add(m.group(1))
        elif isinstance(node, list):
            for item in node:
                _scan(item)
        elif isinstance(node, dict):
            fid = node.get("fileId")
            if isinstance(fid, str) and fid.strip():
                candidate_ids.add(fid.strip())
            for val in node.values():
                _scan(val)

    if isinstance(snapshot, dict):
        _scan(snapshot.get("customFields"))
        _scan(snapshot.get("business"))
    if isinstance(document_elements, list):
        _scan(document_elements)

    if not candidate_ids:
        return {}

    repo = DocumentFileRepository(db, organization_id)
    storage = get_storage()
    uris: dict[str, str] = {}
    for raw_id in candidate_ids:
        try:
            fid = uuid.UUID(raw_id)
        except ValueError:
            continue
        rec = repo.get_file_by_id(fid)
        mime = (rec.mime_type or "").lower() if rec else ""
        if not rec or not mime.startswith("image/") or mime == "image/svg+xml":
            continue
        try:
            raw_bytes = storage.read_bytes(rec.storage_key)
        except Exception as exc:
            logger.warning("Failed reading stored image asset %s: %s", fid, exc)
            continue
        if not raw_bytes:
            continue
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        data_uri = f"data:{mime};base64,{b64}"
        uris[str(fid)] = data_uri
        uris[f"/api/v1/files/{fid}"] = data_uri
    return uris


def _resolve_document_record(
    db: Session,
    organization_id: uuid.UUID,
    doc_id: uuid.UUID,
    kind_hint: str | None = None,
):
    inv_repo = InvoiceRepository(db, organization_id)
    quo_repo = QuotationRepository(db, organization_id)

    doc_obj = None
    doc_kind = "invoice"
    if not kind_hint or kind_hint == "invoice":
        doc_obj = inv_repo.get_by_id(doc_id)
        if doc_obj:
            doc_kind = "invoice"
    if not doc_obj and (not kind_hint or kind_hint == "quotation"):
        doc_obj = quo_repo.get_by_id(doc_id)
        if doc_obj:
            doc_kind = "quotation"

    if not doc_obj:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc_obj, doc_kind


async def render_and_store_document_for_org(
    db: Session,
    organization_id: uuid.UUID,
    doc_id: uuid.UUID,
    kind_hint: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> dict:
    doc_obj, doc_kind, doc_num, snapshot, pdf_bytes = await render_document_pdf_for_org(
        db, organization_id, doc_id, kind_hint=kind_hint
    )

    file_name = f"{doc_num}.pdf"
    key = f"documents/{organization_id}/{doc_kind}s/{doc_num}-{int(time.time() * 1000)}.pdf"
    active_storage = get_storage()
    stored_key = active_storage.save_bytes(key, pdf_bytes, "application/pdf")

    file_rec = DocumentFile(
        organization_id=organization_id,
        document_kind=doc_kind,
        document_id=doc_id,
        document_number=doc_num,
        storage_driver=active_storage.driver_name,
        storage_key=stored_key,
        file_name=file_name,
        mime_type="application/pdf",
        size_bytes=len(pdf_bytes),
        created_by=actor_user_id,
    )
    db.add(file_rec)
    db.flush()

    write_audit_log(
        db,
        organization_id=organization_id,
        user_id=actor_user_id,
        action="document.pdf_generated",
        entity_type=doc_kind,
        entity_id=doc_id,
        metadata={"fileId": str(file_rec.id), "fileName": file_name, "sizeBytes": len(pdf_bytes)},
    )
    db.commit()

    return {
        "fileId": str(file_rec.id),
        "fileName": file_name,
        "sizeBytes": len(pdf_bytes),
        "documentNumber": doc_num,
        "downloadUrl": f"/api/v1/documents/{doc_id}/download?kind={doc_kind}",
        "kind": doc_kind,
        "snapshot": snapshot,
        "pdfBytes": pdf_bytes,
    }


async def render_document_pdf_for_org(
    db: Session,
    organization_id: uuid.UUID,
    doc_id: uuid.UUID,
    *,
    kind_hint: str | None = None,
    duplicate: bool = False,
) -> tuple[Any, str, str, dict[str, Any], bytes]:
    """Render a saved document snapshot without changing or storing the document."""
    doc_obj, doc_kind = _resolve_document_record(db, organization_id, doc_id, kind_hint)
    ver = TemplateRepository(db, organization_id).get_version_by_id(doc_obj.template_version_id)
    paper_config = ver.paper_config_json if ver else {"size": "A4", "widthMm": 210, "heightMm": 297}
    form_fields = ver.form_fields_json if ver else []
    document_elements = ver.document_elements_json if ver else []
    bindings = ver.bindings_json if ver else []
    styling = ver.styling_json if ver else {}
    doc_num = doc_obj.invoice_number if doc_kind == "invoice" else doc_obj.quotation_number
    snapshot = doc_obj.snapshot_json or {}
    attachment_uris = collect_attachment_data_uris(
        db, organization_id, snapshot, document_elements=document_elements
    )
    html_str = render_document_html(
        document_number=doc_num,
        paper_config=paper_config,
        document_elements=document_elements,
        snapshot=snapshot,
        form_fields=form_fields,
        bindings=bindings,
        styling=styling,
        attachment_data_uris=attachment_uris,
        is_preview=False,
    )
    if duplicate:
        html_str = apply_duplicate_mark(html_str)
    paper = get_paper_dimensions(paper_config)
    try:
        pdf_bytes = await render_html_to_pdf(
            html_str,
            width_mm=paper["widthMm"],
            height_mm=paper["heightMm"],
        )
    except PDFRenderTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except PDFRenderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return doc_obj, doc_kind, doc_num, snapshot, pdf_bytes


async def render_and_store_document(
    db: Session,
    ctx: OrgContext,
    doc_id: uuid.UUID,
    kind_hint: str | None = None,
) -> dict:
    return await render_and_store_document_for_org(
        db,
        ctx.organization_id,
        doc_id,
        kind_hint=kind_hint,
        actor_user_id=ctx.user.id,
    )


async def download_document_bytes_for_org(
    db: Session,
    organization_id: uuid.UUID,
    doc_id: uuid.UUID,
    kind_hint: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    duplicate: bool = False,
) -> tuple[bytes, str]:
    doc_obj, doc_kind = _resolve_document_record(db, organization_id, doc_id, kind_hint)
    if duplicate:
        _, _, doc_num, _, data = await render_document_pdf_for_org(
            db,
            organization_id,
            doc_id,
            kind_hint=doc_kind,
            duplicate=True,
        )
        return data, f"{doc_num}-DUPLICATE.pdf"
    file_repo = DocumentFileRepository(db, organization_id)
    file_rec = file_repo.get_latest_for_document(doc_id)

    if file_rec and file_rec.document_kind == doc_kind:
        rec_created = _as_utc(file_rec.created_at)
        doc_updated = _as_utc(getattr(doc_obj, "updated_at", None))
        is_stale_draft = (
            getattr(doc_obj, "status", None) == "Draft"
            and rec_created is not None
            and doc_updated is not None
            and doc_updated > rec_created
        )
        if not is_stale_draft:
            try:
                data = get_storage().read_bytes(file_rec.storage_key)
                if data and data.startswith(b"%PDF-"):
                    return data, file_rec.file_name
            except Exception as exc:
                logger.warning("Cached PDF read failed for document %s, regenerating: %s", doc_id, exc)

    rendered = await render_and_store_document_for_org(
        db,
        organization_id,
        doc_id,
        doc_kind,
        actor_user_id=actor_user_id,
    )
    return rendered["pdfBytes"], rendered["fileName"]


async def download_document_bytes(
    db: Session,
    ctx: OrgContext,
    doc_id: uuid.UUID,
    kind_hint: str | None = None,
    duplicate: bool = False,
) -> tuple[bytes, str]:
    return await download_document_bytes_for_org(
        db,
        ctx.organization_id,
        doc_id,
        kind_hint=kind_hint,
        actor_user_id=ctx.user.id,
        duplicate=duplicate,
    )


async def share_document_whatsapp(
    db: Session,
    ctx: OrgContext,
    doc_id: uuid.UUID,
    *,
    phone: str | None = None,
    kind_hint: str | None = None,
) -> dict:
    rendered = await render_and_store_document(db, ctx, doc_id, kind_hint)
    snapshot = rendered["snapshot"]

    settings_row = OrgRepository(db).get_org_settings(ctx.organization_id)
    cc = settings_row.whatsapp_country_code if settings_row else "91"

    raw_phone = re.sub(r"[^0-9]", "", phone or (snapshot.get("customer") or {}).get("phone") or "")
    normalized_phone = f"{cc}{raw_phone}" if len(raw_phone) == 10 else raw_phone

    biz_name = (snapshot.get("business") or {}).get("businessName") or "BillCraft Business"
    cust_name = (snapshot.get("customer") or {}).get("customerName") or "Customer"
    total_val = float((snapshot.get("totals") or {}).get("grandTotal") or 0)
    total_str = f"{total_val:,.2f}"
    doc_label = "Invoice" if rendered["kind"] == "invoice" else "Quotation"

    message = (
        f"Hello {cust_name},\n\n"
        f"Please find your {doc_label} *{rendered['documentNumber']}* from *{biz_name}* for *Rs. {total_str}*.\n\n"
        f"We have prepared the PDF document ({rendered['fileName']}) for attachment.\n\n"
        f"Thank you for your business!"
    )
    whatsapp_url = (
        f"https://wa.me/{normalized_phone}?text={quote(message)}"
        if normalized_phone
        else f"https://wa.me/?text={quote(message)}"
    )

    db.add(
        DocumentShare(
            organization_id=ctx.organization_id,
            document_kind=rendered["kind"],
            document_id=doc_id,
            channel="whatsapp",
            recipient_phone=normalized_phone,
            message_preview=message,
            shared_by=ctx.user.id,
        )
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="document.shared_whatsapp",
        entity_type=rendered["kind"],
        entity_id=doc_id,
        metadata={"phone": normalized_phone},
    )
    db.commit()

    return {
        "fileId": rendered["fileId"],
        "fileName": rendered["fileName"],
        "recipientPhone": normalized_phone,
        "message": message,
        "whatsappUrl": whatsapp_url,
        "note": "WhatsApp URL opens a pre-filled chat. Attach the downloaded PDF manually in WhatsApp (WhatsApp Web URLs do not attach local files automatically).",
    }
