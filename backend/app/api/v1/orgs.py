"""Organizations, members RBAC, business profile, and settings endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, parse_uuid, resolve_org_context
from app.models.entities import User
from app.schemas.dto import (
    BusinessProfileUpdateRequest,
    InvitationAcceptRequest,
    MemberInviteRequest,
    MemberRoleUpdateRequest,
    OrgSettingsUpdateRequest,
    OrganizationCreateRequest,
)
from app.services import org_service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("/invitations/accept")
def accept_invitation(
    payload: InvitationAcceptRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return org_service.accept_invitation(db, user, payload)


@router.get("")
def list_organizations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return org_service.list_organizations(db, user)


@router.post("", status_code=201)
def create_organization(
    payload: OrganizationCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return org_service.create_organization(db, user, payload)


@router.get("/{org_id}/members")
def list_members(
    org_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"))
    return org_service.list_members(db, ctx.organization_id)


@router.post("/{org_id}/members", status_code=201)
def invite_member(
    org_id: str,
    payload: MemberInviteRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.invite_member(db, ctx.organization_id, user, payload)


@router.get("/{org_id}/invitations")
def list_invitations(
    org_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.list_pending_invitations(db, ctx.organization_id, user)


@router.delete("/{org_id}/invitations/{invitation_id}")
def revoke_invitation(
    org_id: str,
    invitation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.revoke_invitation(db, ctx.organization_id, parse_uuid(invitation_id, "invitationId"), user)


@router.put("/{org_id}/members/{member_id}")
def update_member_role(
    org_id: str,
    member_id: str,
    payload: MemberRoleUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.update_member_role(
        db,
        ctx.organization_id,
        parse_uuid(member_id, "memberId"),
        user,
        payload,
    )


@router.get("/{org_id}/business-profile")
def get_business_profile(
    org_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"))
    return org_service.get_business_profile(db, ctx.organization_id)


@router.put("/{org_id}/business-profile")
def update_business_profile(
    org_id: str,
    payload: BusinessProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.update_business_profile(db, ctx.organization_id, user, payload)


@router.get("/{org_id}/settings")
def get_org_settings(
    org_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"))
    return org_service.get_org_settings(db, ctx.organization_id)


@router.put("/{org_id}/settings")
def update_org_settings(
    org_id: str,
    payload: OrgSettingsUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = resolve_org_context(db, user, parse_uuid(org_id, "orgId"), ["Owner", "Admin"])
    return org_service.update_org_settings(db, ctx.organization_id, user, payload)
