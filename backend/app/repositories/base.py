"""Base multi-tenant repository helpers and audit logging for SQLAlchemy 2.0."""

from typing import Any, Generic, TypeVar
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog

ModelT = TypeVar("ModelT")


class TenantRepository(Generic[ModelT]):
    """Enforces organization_id scoping on every query."""

    def __init__(self, db: Session, model: type[ModelT], organization_id: UUID):
        self.db = db
        self.model = model
        self.organization_id = organization_id

    def list_all(self, include_archived: bool = False) -> list[ModelT]:
        stmt = select(self.model).where(self.model.organization_id == self.organization_id)
        if not include_archived and hasattr(self.model, "is_archived"):
            stmt = stmt.where(self.model.is_archived.is_(False))
        return list(self.db.scalars(stmt).all())

    def get_by_id(self, entity_id: UUID) -> ModelT | None:
        stmt = select(self.model).where(
            self.model.id == entity_id,
            self.model.organization_id == self.organization_id,
        )
        return self.db.scalar(stmt)


def write_audit_log(
    db: Session,
    *,
    organization_id: UUID,
    user_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: str | UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
