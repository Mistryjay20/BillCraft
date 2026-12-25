"""Tenant-scoped, idempotent initialization of BillCraft's built-in samples."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.core.deps import OrgContext
from app.core.rls import set_rls_context
from app.document_engine.default_templates import SAMPLE_TEMPLATES
from app.models.entities import Template, TemplateVersion
from app.repositories.base import write_audit_log
from app.repositories.org_repo import OrgRepository


def add_missing_sample_templates(db: Session, organization_id, user_id) -> list[Template]:
    """Add missing named sample templates without changing any existing template."""
    existing_rows = db.execute(
        select(Template.document_type, Template.name).where(
            Template.organization_id == organization_id
        )
    ).all()
    existing_keys = {(row[0], row[1]) for row in existing_rows}
    created: list[Template] = []

    for definition in SAMPLE_TEMPLATES:
        key = (definition["documentType"], definition["name"])
        if key in existing_keys:
            continue

        template = Template(
            organization_id=organization_id,
            name=definition["name"],
            description=definition.get("description", ""),
            document_type=definition["documentType"],
            paper_size=definition["paperConfig"]["size"],
            current_version=1,
            is_archived=False,
            created_by=user_id,
        )
        db.add(template)
        db.flush()
        db.add(
            TemplateVersion(
                template_id=template.id,
                version_number=1,
                paper_config_json=definition["paperConfig"],
                form_fields_json=definition["formFields"],
                document_elements_json=definition["documentElements"],
                bindings_json=definition["bindings"],
                styling_json=definition["styling"],
                created_by=user_id,
            )
        )
        existing_keys.add(key)
        created.append(template)

    return created


def seed_samples_for_organization(db: Session, ctx: OrgContext) -> dict:
    """Explicitly seed missing samples for an existing organization, atomically."""
    if ctx.role not in {"Owner", "Admin", "Staff"}:
        raise HTTPException(status_code=403, detail="Template management permission is required.")

    set_rls_context(
        db,
        org_id=ctx.organization_id,
        user_id=ctx.user.id,
        mode="tenant",
    )
    org_repo = OrgRepository(db)
    try:
        if not org_repo.lock_organization(ctx.organization_id):
            raise HTTPException(status_code=404, detail="Organization not found.")
        actor_role = org_repo.get_active_member_role(ctx.organization_id, ctx.user.id)
        if actor_role not in {"Owner", "Admin", "Staff"}:
            raise HTTPException(status_code=403, detail="Template management permission is required.")

        created = add_missing_sample_templates(db, ctx.organization_id, ctx.user.id)
        for template in created:
            write_audit_log(
                db,
                organization_id=ctx.organization_id,
                user_id=ctx.user.id,
                action="template.sample_seeded",
                entity_type="template",
                entity_id=template.id,
                metadata={"name": template.name, "documentType": template.document_type},
            )
        response_items = [
            {
                "id": str(template.id),
                "name": template.name,
                "documentType": template.document_type,
                "paperSize": template.paper_size,
                "isArchived": template.is_archived,
            }
            for template in created
        ]
        db.commit()
        return {
            "addedCount": len(created),
            "items": response_items,
        }
    except Exception:
        db.rollback()
        raise
