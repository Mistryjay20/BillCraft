import uuid
from typing import Optional
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt

from app.core.database import get_db
from app.core.rls import set_rls_context
from app.core.security import decode_access_token
from app.models.entities import User, OrganizationUser

bearer_scheme = HTTPBearer(auto_error=False)


def parse_uuid(value: str | uuid.UUID, field_name: str = "id") -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=400, detail=f"Invalid {field_name} UUID")


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing authentication credentials")
    try:
        payload = decode_access_token(creds.credentials)
        if payload.get("type") != "access":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    # Bind authenticated user identity for RLS BEFORE loading the user row
    set_rls_context(db, user_id=user_id, mode="tenant")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or missing user")
    return user


class OrgContext:
    def __init__(self, organization_id: uuid.UUID, role: str, user: User):
        self.organization_id = organization_id
        self.role = role
        self.user = user


def resolve_org_context(
    db: Session,
    user: User,
    target_org_id: Optional[uuid.UUID],
    allowed_roles: Optional[list[str]] = None,
) -> OrgContext:
    # Ensure user identity is bound (without trusting target_org_id prior to membership check)
    set_rls_context(db, user_id=user.id, mode="tenant")

    if target_org_id is not None:
        membership = (
            db.query(OrganizationUser)
            .filter(OrganizationUser.organization_id == target_org_id, OrganizationUser.user_id == user.id)
            .first()
        )
        if not membership:
            raise HTTPException(status_code=403, detail="Forbidden: User does not belong to organization")
    else:
        membership = (
            db.query(OrganizationUser)
            .filter(OrganizationUser.user_id == user.id)
            .order_by(OrganizationUser.created_at.asc())
            .first()
        )
        if not membership:
            raise HTTPException(status_code=403, detail="No organization membership found")

    if allowed_roles and membership.role not in allowed_roles:
        raise HTTPException(status_code=403, detail=f"Role '{membership.role}' lacks permission")

    # Bind verified organization context for PostgreSQL RLS ONLY after membership & RBAC succeed
    set_rls_context(db, org_id=membership.organization_id, user_id=user.id, mode="tenant")

    return OrgContext(organization_id=membership.organization_id, role=membership.role, user=user)


def require_org_role(allowed_roles: Optional[list[str]] = None):
    def _dep(
        x_organization_id: Optional[str] = Header(default=None),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> OrgContext:
        org_id = parse_uuid(x_organization_id, "X-Organization-Id") if x_organization_id else None
        return resolve_org_context(db, user, org_id, allowed_roles)

    return _dep
