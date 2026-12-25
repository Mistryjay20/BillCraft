"""Template management, schema validation, versioning, and duplication endpoints."""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import OrgContext, parse_uuid, require_org_role
from app.schemas.dto import TemplateCreateRequest, TemplatePreviewRequest, TemplateUpdateRequest
from app.services import sample_template_service, template_service

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("")
def list_templates(
    search: str = Query(default=""),
    documentType: str = Query(default=""),
    category: str = Query(default=""),
    includeArchived: bool = Query(default=False),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return template_service.list_templates(
        db,
        ctx,
        search=search,
        document_type=documentType,
        category=category,
        include_archived=includeArchived,
    )


@router.post("", status_code=201)
def create_template(
    payload: TemplateCreateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return template_service.create_template(db, ctx, payload)


@router.post("/seed-samples")
def seed_sample_templates(
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    """Add the built-in sample set without overwriting existing tenant templates."""
    return sample_template_service.seed_samples_for_organization(db, ctx)


@router.post("/preview-html")
def preview_template_html(
    payload: TemplatePreviewRequest,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return template_service.render_template_preview_html(db, ctx, payload)


@router.post("/preview-pdf")
async def preview_template_pdf(
    payload: TemplatePreviewRequest,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    pdf_bytes = await template_service.render_template_preview_pdf(db, ctx, payload)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="template-preview.pdf"'},
    )


@router.get("/{tpl_id}")
def get_template(
    tpl_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return template_service.get_template(db, ctx, parse_uuid(tpl_id, "templateId"))


@router.put("/{tpl_id}")
def update_template(
    tpl_id: str,
    payload: TemplateUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return template_service.update_template(db, ctx, parse_uuid(tpl_id, "templateId"), payload)


@router.delete("/{tpl_id}")
def delete_template(
    tpl_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    return template_service.delete_template(db, ctx, parse_uuid(tpl_id, "templateId"))


@router.get("/{tpl_id}/versions")
def list_template_versions(
    tpl_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return template_service.list_template_versions(db, ctx, parse_uuid(tpl_id, "templateId"))


@router.post("/{tpl_id}/versions/{version_number}/restore")
def restore_template_version(
    tpl_id: str,
    version_number: int,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return template_service.restore_template_version(db, ctx, parse_uuid(tpl_id, "templateId"), version_number)


@router.post("/{tpl_id}/duplicate", status_code=201)
def duplicate_template(
    tpl_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return template_service.duplicate_template(db, ctx, parse_uuid(tpl_id, "templateId"))
