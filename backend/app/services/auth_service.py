"""Authentication service: registration, login, refresh rotation, logout, and session profile."""

import re
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rls import set_rls_context
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.services.sample_template_service import add_missing_sample_templates
from app.models.entities import (
    BusinessProfile,
    Organization,
    OrganizationSetting,
    OrganizationUser,
    RefreshToken,
    User,
)
from app.repositories.org_repo import OrgRepository
from app.schemas.dto import LoginRequest, RegisterRequest


def _slugify(text: str, suffix: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "business"
    return f"{clean}-{suffix}"


def _serialize_user(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "fullName": user.full_name,
        "avatarUrl": user.avatar_url,
    }


def _serialize_org_membership(org: Organization, role: str) -> dict:
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "currency": org.currency,
        "role": role,
    }


def seed_default_template(db: Session, organization_id, user_id) -> None:
    """Seed all missing built-in templates inside the caller's transaction."""
    add_missing_sample_templates(db, organization_id, user_id)


def register_user(db: Session, payload: RegisterRequest) -> dict:
    set_rls_context(db, mode="auth")
    repo = OrgRepository(db)
    email = payload.email.strip().lower()
    full_name = payload.fullName.strip()
    if not email or not full_name:
        raise HTTPException(status_code=400, detail="email, password, and fullName are required.")
    if repo.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    org_name = (payload.organizationName or f"{full_name}'s Business").strip()
    org = Organization(name=org_name, slug=_slugify(org_name, str(user.id)[:6]), currency="INR")
    db.add(org)
    db.flush()

    # Bind the newly created org_id & user_id while retaining auth mode for refresh_tokens insert
    set_rls_context(db, org_id=org.id, user_id=user.id, mode="auth")

    db.add(OrganizationUser(organization_id=org.id, user_id=user.id, role="Owner"))
    db.add(
        BusinessProfile(
            organization_id=org.id,
            business_name=org_name,
            legal_name=org_name,
            trade_name=org_name,
            business_type="Proprietorship",
            state="Gujarat",
            state_code="24",
            default_place_of_supply="Gujarat",
            email=email,
            logo_url="/src/assets/images/shree_enterprises_logo_1794545384963.jpg",
            default_terms="Subject to local jurisdiction.",
        )
    )
    db.add(OrganizationSetting(organization_id=org.id))
    seed_default_template(db, org.id, user.id)

    access_tok = create_access_token(str(user.id), user.email, user.full_name)
    refresh_tok = create_refresh_token(str(user.id))
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_tok),
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    db.commit()
    return {
        "accessToken": access_tok,
        "refreshToken": refresh_tok,
        "user": _serialize_user(user),
        "organizations": [_serialize_org_membership(org, "Owner")],
    }


def login_user(db: Session, payload: LoginRequest) -> dict:
    set_rls_context(db, mode="auth")
    repo = OrgRepository(db)
    user = repo.get_user_by_email(payload.email)
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    memberships = repo.get_user_organizations(user.id)
    access_tok = create_access_token(str(user.id), user.email, user.full_name)
    refresh_tok = create_refresh_token(str(user.id))
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_tok),
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    db.commit()
    return {
        "accessToken": access_tok,
        "refreshToken": refresh_tok,
        "user": _serialize_user(user),
        "organizations": [_serialize_org_membership(org, role) for org, role in memberships],
    }


def refresh_tokens(db: Session, refresh_token: str) -> dict:
    try:
        decoded = decode_refresh_token(refresh_token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    set_rls_context(db, mode="auth")
    repo = OrgRepository(db)
    row = repo.get_refresh_token(hash_token(refresh_token))
    now = datetime.now(timezone.utc)
    if not row:
        raise HTTPException(status_code=401, detail="Refresh token expired or revoked")
    if row.revoked_at is not None:
        # Possible refresh-token replay: revoke all active refresh tokens for this user
        repo.revoke_all_user_refresh_tokens(row.user_id, now)
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token expired or revoked")
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        raise HTTPException(status_code=401, detail="Refresh token expired or revoked")

    row.revoked_at = now
    import uuid

    user = repo.get_user_by_id(uuid.UUID(decoded["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found")

    access_tok = create_access_token(str(user.id), user.email, user.full_name)
    new_refresh_tok = create_refresh_token(str(user.id))
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_refresh_tok),
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    db.commit()
    return {"accessToken": access_tok, "refreshToken": new_refresh_tok}


def logout_user(db: Session, refresh_token: str | None) -> dict:
    if refresh_token:
        set_rls_context(db, mode="auth")
        repo = OrgRepository(db)
        row = repo.get_refresh_token(hash_token(refresh_token))
        if row and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            db.commit()
    return {"success": True}


def get_me(db: Session, user: User) -> dict:
    repo = OrgRepository(db)
    memberships = repo.get_user_organizations(user.id)
    return {
        "user": _serialize_user(user),
        "organizations": [_serialize_org_membership(org, role) for org, role in memberships],
    }
