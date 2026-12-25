"""PDF document generation, binary download, and WhatsApp share endpoints."""

from typing import Literal, Optional
from fastapi import APIRouter, Body, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import OrgContext, parse_uuid, require_org_role
from app.schemas.dto import DocumentGenerateRequest, DocumentShareRequest
from app.services import document_service

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/{doc_id}/generate", status_code=201)
async def generate_document(
    doc_id: str,
    payload: Optional[DocumentGenerateRequest] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    rendered = await document_service.render_and_store_document(
        db,
        ctx,
        parse_uuid(doc_id, "documentId"),
        kind_hint=payload.kind if payload else None,
    )
    return {
        "fileId": rendered["fileId"],
        "fileName": rendered["fileName"],
        "sizeBytes": rendered["sizeBytes"],
        "documentNumber": rendered["documentNumber"],
        "downloadUrl": rendered["downloadUrl"],
    }


@router.get("/{doc_id}/download")
async def download_document(
    doc_id: str,
    kind: Optional[str] = Query(default=None),
    copy: Literal["original", "duplicate"] = Query(default="original"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    data, file_name = await document_service.download_document_bytes(
        db,
        ctx,
        parse_uuid(doc_id, "documentId"),
        kind_hint=kind,
        duplicate=copy == "duplicate",
    )
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/{doc_id}/share")
async def share_document(
    doc_id: str,
    payload: Optional[DocumentShareRequest] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return await document_service.share_document_whatsapp(
        db,
        ctx,
        parse_uuid(doc_id, "documentId"),
        phone=payload.phone if payload else None,
        kind_hint=payload.kind if payload else None,
    )
