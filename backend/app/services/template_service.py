"""Template management, schema validation, versioning, duplication, and archive/delete service."""

import uuid
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.deps import OrgContext
from app.document_engine.html_renderer import get_paper_dimensions, render_document_html
from app.document_engine.schema_engine import validate_template_schema
from app.models.entities import Template, TemplateVersion
from app.pdf.playwright_renderer import PDFRenderError, PDFRenderTimeoutError, render_html_to_pdf
from app.repositories.base import write_audit_log
from app.repositories.org_repo import OrgRepository
from app.repositories.template_repo import TemplateRepository
from app.schemas.dto import TemplateCreateRequest, TemplatePreviewRequest, TemplateUpdateRequest
from app.services.document_service import collect_attachment_data_uris

DOCUMENT_CATEGORY_TYPES = {
    "invoice": {"gst_invoice", "non_gst_invoice", "retail_bill", "service_invoice"},
    "quotation": {"quotation"},
    "payment_receipt": {"payment_receipt"},
}


def document_category(document_type: str | None) -> str:
    clean = str(document_type or "").strip().lower()
    for category, types in DOCUMENT_CATEGORY_TYPES.items():
        if clean in types:
            return category
    return "other"


def hydrate_template(repo: TemplateRepository, tpl: Template) -> dict:
    ver = repo.get_version(tpl.id, tpl.current_version)
    return {
        "id": str(tpl.id),
        "organizationId": str(tpl.organization_id),
        "name": tpl.name,
        "description": tpl.description or "",
        "documentType": tpl.document_type,
        "category": document_category(tpl.document_type),
        "paperSize": tpl.paper_size,
        "currentVersion": tpl.current_version,
        "currentVersionId": str(ver.id) if ver else None,
        "isArchived": bool(tpl.is_archived),
        "createdAt": tpl.created_at.isoformat(),
        "updatedAt": tpl.updated_at.isoformat(),
        "paperConfig": ver.paper_config_json if ver else {"size": tpl.paper_size, "widthMm": 210, "heightMm": 297},
        "formFields": ver.form_fields_json if ver else [],
        "documentElements": ver.document_elements_json if ver else [],
        "bindings": ver.bindings_json if ver else [],
        "styling": ver.styling_json if ver else {},
    }


def list_templates(
    db: Session,
    ctx: OrgContext,
    *,
    search: str = "",
    document_type: str = "",
    category: str = "",
    include_archived: bool = False,
) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    clean_category = (category or "").strip().lower()
    if clean_category and clean_category not in {*DOCUMENT_CATEGORY_TYPES, "other"}:
        raise HTTPException(status_code=400, detail="Unsupported template category.")
    if clean_category and document_type and document_category(document_type) != clean_category:
        raise HTTPException(status_code=400, detail="Document type does not belong to the requested template category.")
    rows = repo.list_templates(search=search, document_type=document_type, include_archived=include_archived)
    if clean_category:
        rows = [row for row in rows if document_category(row.document_type) == clean_category]
    return {"items": [hydrate_template(repo, t) for t in rows]}


def create_template(db: Session, ctx: OrgContext, payload: TemplateCreateRequest) -> dict:
    name = payload.name.strip()
    if not name or not payload.documentType.strip():
        raise HTTPException(status_code=400, detail="Template name and documentType are required.")

    paper_config = payload.paperConfig or {
        "size": payload.paperSize or "A4",
        "widthMm": 210,
        "heightMm": 297,
    }
    paper_size = str(paper_config.get("size") or payload.paperSize or "A4")

    validation = validate_template_schema(
        {
            "documentType": payload.documentType,
            "paperConfig": paper_config,
            "formFields": payload.formFields,
            "documentElements": payload.documentElements,
            "bindings": payload.bindings,
        }
    )
    if validation["errors"]:
        raise HTTPException(status_code=400, detail=" ".join(validation["errors"]))

    tpl = Template(
        organization_id=ctx.organization_id,
        name=name,
        description=(payload.description or "").strip(),
        document_type=payload.documentType,
        paper_size=paper_size,
        current_version=1,
        is_archived=False,
        created_by=ctx.user.id,
    )
    db.add(tpl)
    db.flush()

    db.add(
        TemplateVersion(
            template_id=tpl.id,
            version_number=1,
            paper_config_json=paper_config,
            form_fields_json=payload.formFields,
            document_elements_json=payload.documentElements,
            bindings_json=payload.bindings,
            styling_json=payload.styling,
            created_by=ctx.user.id,
        )
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="template.created",
        entity_type="template",
        entity_id=tpl.id,
        metadata={"name": name},
    )
    db.commit()
    db.refresh(tpl)
    repo = TemplateRepository(db, ctx.organization_id)
    return hydrate_template(repo, tpl)


def get_template(db: Session, ctx: OrgContext, tpl_id: uuid.UUID) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    return hydrate_template(repo, tpl)


def update_template(db: Session, ctx: OrgContext, tpl_id: uuid.UUID, payload: TemplateUpdateRequest) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")

    if payload.archive is not None:
        tpl.is_archived = bool(payload.archive)
        write_audit_log(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            action="template.archived" if tpl.is_archived else "template.restored",
            entity_type="template",
            entity_id=tpl.id,
            metadata={},
        )
        db.commit()
        db.refresh(tpl)
        return hydrate_template(repo, tpl)

    current_ver = repo.get_version(tpl.id, tpl.current_version)
    form_fields = payload.formFields if payload.formFields is not None else (current_ver.form_fields_json if current_ver else [])
    doc_elements = payload.documentElements if payload.documentElements is not None else (current_ver.document_elements_json if current_ver else [])
    bindings = payload.bindings if payload.bindings is not None else (current_ver.bindings_json if current_ver else [])
    paper_config = payload.paperConfig if payload.paperConfig is not None else (current_ver.paper_config_json if current_ver else {"size": tpl.paper_size, "widthMm": 210, "heightMm": 297})
    styling = payload.styling if payload.styling is not None else (current_ver.styling_json if current_ver else {})

    next_doc_type = payload.documentType if payload.documentType is not None else tpl.document_type
    validation = validate_template_schema(
        {
            "documentType": next_doc_type,
            "paperConfig": paper_config,
            "formFields": form_fields,
            "documentElements": doc_elements,
            "bindings": bindings,
        }
    )
    if validation["errors"]:
        raise HTTPException(status_code=400, detail=" ".join(validation["errors"]))

    tpl.name = (payload.name or tpl.name).strip()
    if payload.description is not None:
        tpl.description = payload.description
    if payload.documentType is not None:
        tpl.document_type = payload.documentType
    tpl.paper_size = str(paper_config.get("size") or payload.paperSize or tpl.paper_size)
    tpl.current_version += 1

    db.add(
        TemplateVersion(
            template_id=tpl.id,
            version_number=tpl.current_version,
            paper_config_json=paper_config,
            form_fields_json=form_fields,
            document_elements_json=doc_elements,
            bindings_json=bindings,
            styling_json=styling,
            created_by=ctx.user.id,
        )
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="template.version_saved",
        entity_type="template",
        entity_id=tpl.id,
        metadata={"version": tpl.current_version},
    )
    db.commit()
    db.refresh(tpl)
    return hydrate_template(repo, tpl)


def delete_template(db: Session, ctx: OrgContext, tpl_id: uuid.UUID) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")

    if repo.is_referenced_by_documents(tpl.id):
        tpl.is_archived = True
        db.commit()
        return {"archived": True, "detail": "Template is linked to historical documents and was archived."}

    name = tpl.name
    db.delete(tpl)
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="template.deleted",
        entity_type="template",
        entity_id=tpl_id,
        metadata={"name": name},
    )
    db.commit()
    return {"deleted": True}


def list_template_versions(db: Session, ctx: OrgContext, tpl_id: uuid.UUID) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    rows = repo.list_versions(tpl.id)
    return {
        "items": [
            {
                "id": str(v.id),
                "versionNumber": v.version_number,
                "createdAt": v.created_at.isoformat(),
                "createdByName": creator_name or "System",
                "paperConfig": v.paper_config_json,
                "formFields": v.form_fields_json,
                "documentElements": v.document_elements_json,
                "bindings": v.bindings_json,
                "styling": v.styling_json,
            }
            for v, creator_name in rows
        ]
    }


def duplicate_template(db: Session, ctx: OrgContext, tpl_id: uuid.UUID) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    ver = repo.get_version(tpl.id, tpl.current_version)
    if not ver:
        raise HTTPException(status_code=404, detail="Template version not found")

    copy = Template(
        organization_id=ctx.organization_id,
        name=f"{tpl.name} (Copy)",
        description=tpl.description,
        document_type=tpl.document_type,
        paper_size=tpl.paper_size,
        current_version=1,
        is_archived=False,
        created_by=ctx.user.id,
    )
    db.add(copy)
    db.flush()
    db.add(
        TemplateVersion(
            template_id=copy.id,
            version_number=1,
            paper_config_json=ver.paper_config_json,
            form_fields_json=ver.form_fields_json,
            document_elements_json=ver.document_elements_json,
            bindings_json=ver.bindings_json,
            styling_json=ver.styling_json,
            created_by=ctx.user.id,
        )
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="template.duplicated",
        entity_type="template",
        entity_id=copy.id,
        metadata={"sourceId": str(tpl.id)},
    )
    db.commit()
    db.refresh(copy)
    return hydrate_template(repo, copy)


def restore_template_version(db: Session, ctx: OrgContext, tpl_id: uuid.UUID, version_number: int) -> dict:
    repo = TemplateRepository(db, ctx.organization_id)
    tpl = repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    source_ver = repo.get_version(tpl.id, version_number)
    if not source_ver:
        raise HTTPException(status_code=404, detail=f"Template version v{version_number} not found")

    tpl.current_version += 1
    tpl.paper_size = str((source_ver.paper_config_json or {}).get("size") or tpl.paper_size)
    db.add(
        TemplateVersion(
            template_id=tpl.id,
            version_number=tpl.current_version,
            paper_config_json=source_ver.paper_config_json,
            form_fields_json=source_ver.form_fields_json,
            document_elements_json=source_ver.document_elements_json,
            bindings_json=source_ver.bindings_json,
            styling_json=source_ver.styling_json,
            created_by=ctx.user.id,
        )
    )
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="template.version_restored",
        entity_type="template",
        entity_id=tpl.id,
        metadata={"restoredFromVersion": version_number, "newVersion": tpl.current_version},
    )
    db.commit()
    db.refresh(tpl)
    return hydrate_template(repo, tpl)


def _build_sample_preview_snapshot(db: Session, ctx: OrgContext, payload: TemplatePreviewRequest) -> dict:
    biz = OrgRepository(db).get_business_profile(ctx.organization_id)
    is_gst = payload.documentType != "non_gst_invoice"
    business_block = {
        "businessName": (biz.business_name if biz and biz.business_name else "Shree Enterprises"),
        "legalName": (biz.legal_name if biz and biz.legal_name else (biz.business_name if biz else "Shree Enterprises Pvt Ltd")),
        "tradeName": (biz.trade_name if biz and biz.trade_name else (biz.business_name if biz else "Shree Enterprises")),
        "businessType": (biz.business_type if biz and biz.business_type else "Private Limited"),
        "address": (biz.address if biz and biz.address else "402 Textile & Commercial Hub, Ring Road, Surat"),
        "city": (biz.city if biz and biz.city else "Surat"),
        "state": (biz.state if biz and biz.state else "Gujarat"),
        "stateCode": (biz.state_code if biz and biz.state_code else "24"),
        "pincode": (biz.pincode if biz and biz.pincode else "395002"),
        "phone": (biz.phone if biz and biz.phone else "+91 98250 11223"),
        "email": (biz.email if biz and biz.email else "billing@shreeenterprises.in"),
        "website": (biz.website if biz and biz.website else "https://shreeenterprises.in"),
        "gstin": (biz.gstin if biz and biz.gstin else "24AABCS1429B1Z5"),
        "pan": (biz.pan if biz and biz.pan else "AABCS1429B"),
        "bankDetails": (biz.bank_details if biz and biz.bank_details else "HDFC Bank · A/C 50200012345678 · IFSC HDFC0000123"),
        "upiId": (biz.upi_id if biz and biz.upi_id else "shreeenterprises@hdfcbank"),
        "logoUrl": (biz.logo_url if biz and biz.logo_url else ""),
        "defaultTerms": (biz.default_terms if biz and biz.default_terms else "Subject to local jurisdiction."),
        "authorizedSignatoryName": (biz.authorized_signatory_name if biz and biz.authorized_signatory_name else "Rajesh Patel"),
        "authorizedSignatoryDesignation": (biz.authorized_signatory_designation if biz and biz.authorized_signatory_designation else "Authorized Signatory"),
        "signatureUrl": (biz.signature_url if biz and biz.signature_url else ""),
    }
    return {
        "business": business_block,
        "customer": {
            "customerName": "Patel Traders Pvt Ltd",
            "billingAddress": "14 APMC Market Yard, Navsari, Gujarat 396445",
            "phone": "+91 98791 44556",
            "email": "accounts@pateltraders.in",
            "gstin": "24AAACP1092D1Z9",
            "pan": "AAACP1092D",
            "state": "Gujarat",
            "stateCode": "24",
        },
        "meta": {
            "issueDate": "2026-11-12",
            "dueDate": "2026-11-27",
            "referenceNumber": "PO-2026-884",
            "paymentMode": "NEFT / UPI",
            "placeOfSupply": business_block["state"] or "Gujarat",
            "termsAndConditions": business_block["defaultTerms"],
        },
        "customFields": payload.customFields or {},
        "items": [
            {
                "name": "Office Chair",
                "hsnSac": "9401",
                "unit": "Nos",
                "quantity": 2,
                "unitPrice": 4500,
                "discountPercent": 0,
                "gstRate": 18 if is_gst else 0,
                "totalTax": 1620 if is_gst else 0,
                "lineTotal": 10620 if is_gst else 9000,
            },
            {
                "name": "Mechanical Keyboard",
                "hsnSac": "8471",
                "unit": "Nos",
                "quantity": 1,
                "unitPrice": 1000,
                "discountPercent": 0,
                "gstRate": 18 if is_gst else 0,
                "totalTax": 180 if is_gst else 0,
                "lineTotal": 1180 if is_gst else 1000,
            },
        ],
        "totals": {
            "subtotal": 10000,
            "totalDiscount": 0,
            "cgstTotal": 900 if is_gst else 0,
            "sgstTotal": 900 if is_gst else 0,
            "igstTotal": 0,
            "taxTotal": 1800 if is_gst else 0,
            "roundOff": 0,
            "grandTotal": 11800 if is_gst else 10000,
            "amountInWords": "Rupees Eleven Thousand Eight Hundred Only" if is_gst else "Rupees Ten Thousand Only",
        },
        "isGst": is_gst,
    }


def render_template_preview_html(db: Session, ctx: OrgContext, payload: TemplatePreviewRequest) -> dict:
    validation = validate_template_schema(
        {
            "documentType": payload.documentType,
            "paperConfig": payload.paperConfig,
            "formFields": payload.formFields,
            "documentElements": payload.documentElements,
            "bindings": payload.bindings,
        }
    )
    if validation["errors"]:
        raise HTTPException(status_code=400, detail=" ".join(validation["errors"]))

    snapshot = _build_sample_preview_snapshot(db, ctx, payload)
    attachment_uris = collect_attachment_data_uris(
        db,
        ctx.organization_id,
        snapshot,
        document_elements=payload.documentElements,
    )
    html_str = render_document_html(
        document_number=payload.documentNumber or "INV-2026-0001",
        paper_config=payload.paperConfig,
        document_elements=payload.documentElements,
        snapshot=snapshot,
        form_fields=payload.formFields,
        bindings=payload.bindings,
        styling=payload.styling,
        attachment_data_uris=attachment_uris,
        is_preview=True,
    )
    return {"html": html_str, "validation": validation}


async def render_template_preview_pdf(db: Session, ctx: OrgContext, payload: TemplatePreviewRequest) -> bytes:
    preview = render_template_preview_html(db, ctx, payload)
    paper = get_paper_dimensions(payload.paperConfig)
    try:
        return await render_html_to_pdf(
            preview["html"],
            width_mm=paper["widthMm"],
            height_mm=paper["heightMm"],
        )
    except PDFRenderTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except PDFRenderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
