"""Tenant-scoped Template and TemplateVersion repository."""

from uuid import UUID
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Invoice, Quotation, Template, TemplateVersion, User


class TemplateRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_templates(
        self,
        *,
        search: str = "",
        document_type: str = "",
        include_archived: bool = False,
    ) -> list[Template]:
        stmt = select(Template).where(Template.organization_id == self.organization_id)
        if not include_archived:
            stmt = stmt.where(Template.is_archived.is_(False))
        if document_type:
            stmt = stmt.where(Template.document_type == document_type)
        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Template.name).like(pattern),
                    func.lower(func.coalesce(Template.description, "")).like(pattern),
                )
            )
        stmt = stmt.order_by(Template.updated_at.desc())
        return list(self.db.scalars(stmt).all())

    def get_by_id(self, template_id: UUID) -> Template | None:
        return self.db.execute(
            select(Template).where(
                Template.id == template_id,
                Template.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def get_first_active_by_type(self, document_type: str) -> Template | None:
        return self.db.execute(
            select(Template)
            .where(
                Template.organization_id == self.organization_id,
                Template.document_type == document_type,
                Template.is_archived.is_(False),
            )
            .limit(1)
        ).scalar_one_or_none()

    def get_version(self, template_id: UUID, version_number: int) -> TemplateVersion | None:
        return self.db.execute(
            select(TemplateVersion).where(
                TemplateVersion.template_id == template_id,
                TemplateVersion.version_number == version_number,
            )
        ).scalar_one_or_none()

    def get_version_by_id(self, version_id: UUID) -> TemplateVersion | None:
        return self.db.get(TemplateVersion, version_id)

    def list_versions(self, template_id: UUID) -> list[tuple[TemplateVersion, str | None]]:
        rows = self.db.execute(
            select(TemplateVersion, User.full_name)
            .outerjoin(User, User.id == TemplateVersion.created_by)
            .where(TemplateVersion.template_id == template_id)
            .order_by(TemplateVersion.version_number.desc())
        ).all()
        return [(v, name) for v, name in rows]

    def is_referenced_by_documents(self, template_id: UUID) -> bool:
        inv_exists = self.db.execute(
            select(Invoice.id).where(Invoice.template_id == template_id).limit(1)
        ).scalar_one_or_none()
        if inv_exists is not None:
            return True
        quo_exists = self.db.execute(
            select(Quotation.id).where(Quotation.template_id == template_id).limit(1)
        ).scalar_one_or_none()
        return quo_exists is not None

    def count_active(self) -> int:
        return int(
            self.db.execute(
                select(func.count(Template.id)).where(
                    Template.organization_id == self.organization_id,
                    Template.is_archived.is_(False),
                )
            ).scalar_one()
        )
