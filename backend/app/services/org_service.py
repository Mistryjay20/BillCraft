"""Organization, member RBAC, business profile, and settings service."""

import uuid
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.rls import rls_context_scope, set_rls_context
from app.models.entities import BusinessProfile, Organization, OrganizationInvitation, OrganizationSetting, OrganizationUser, User
from app.repositories.base import write_audit_log
from app.repositories.org_repo import OrgRepository
from app.schemas.dto import (
    BusinessProfileUpdateRequest,
    InvitationAcceptRequest,
    MemberInviteRequest,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrgSettingsUpdateRequest,
)
from app.services.auth_service import _slugify, seed_default_template
from app.services.numbering_service import (
    get_next_sequence_preview,
    get_next_sequence_value,
    validate_number_pattern,
    validate_number_format,
)
from app.services.validation_service import (
    PAYMENT_TERM_DAYS,
    resolve_state_and_code,
    validate_gst_rate,
    validate_gstin,
    validate_image_asset_url,
    validate_pan,
    validate_pincode,
)


def _serialize_business_profile(profile: BusinessProfile | None) -> dict | None:
    if not profile:
        return None
    return {
        "businessName": profile.business_name,
        "legalName": profile.legal_name or profile.business_name,
        "tradeName": profile.trade_name or profile.business_name,
        "businessType": profile.business_type or "Proprietorship",
        "gstin": profile.gstin or "",
        "pan": profile.pan or "",
        "phone": profile.phone or "",
        "email": profile.email or "",
        "website": profile.website or "",
        "address": profile.address or "",
        "city": profile.city or "",
        "state": profile.state,
        "stateCode": profile.state_code or "24",
        "pincode": profile.pincode or "",
        "defaultPlaceOfSupply": profile.default_place_of_supply or profile.state,
        "logoUrl": profile.logo_url or "",
        "upiId": profile.upi_id or "",
        "bankDetails": profile.bank_details or "",
        "defaultTerms": profile.default_terms or "",
        "authorizedSignatoryName": profile.authorized_signatory_name or "",
        "authorizedSignatoryDesignation": profile.authorized_signatory_designation or "",
        "signatureUrl": profile.signature_url or "",
        "updatedAt": profile.updated_at.isoformat() if profile.updated_at else None,
    }


def _serialize_org_settings(
    db: Session,
    org: Organization | None,
    settings_row: OrganizationSetting | None,
) -> dict | None:
    if not settings_row:
        return None
    return {
        "organizationName": org.name if org else "",
        "currency": org.currency if org else "INR",
        "invoicePrefix": settings_row.invoice_prefix,
        "invoiceSuffix": settings_row.invoice_suffix or "",
        "invoiceNumberPattern": settings_row.invoice_number_pattern or "",
        "invoiceStartNumber": int(settings_row.invoice_start_number or 1),
        "invoicePadding": int(settings_row.invoice_padding or 4),
        "quotationPrefix": settings_row.quotation_prefix,
        "quotationSuffix": settings_row.quotation_suffix or "",
        "quotationNumberPattern": settings_row.quotation_number_pattern or "",
        "quotationStartNumber": int(settings_row.quotation_start_number or 1),
        "quotationPadding": int(settings_row.quotation_padding or 4),
        "fiscalYearLabel": settings_row.fiscal_year_label,
        "defaultPaymentTerms": settings_row.default_payment_terms or "Net 15",
        "defaultPaymentTermsDays": int(settings_row.default_payment_terms_days if settings_row.default_payment_terms_days is not None else 15),
        "defaultGstEnabled": bool(settings_row.default_gst_enabled),
        "defaultGstRate": float(settings_row.default_gst_rate if settings_row.default_gst_rate is not None else Decimal("18.00")),
        "taxInclusiveDefault": bool(settings_row.tax_inclusive_default),
        "roundOffEnabled": bool(settings_row.round_off_enabled),
        "whatsappCountryCode": settings_row.whatsapp_country_code,
        "defaultDocumentNotes": settings_row.default_document_notes or "",
        "showBankDetails": bool(settings_row.show_bank_details),
        "showUpiQr": bool(settings_row.show_upi_qr),
        "showSignature": bool(settings_row.show_signature),
        "nextInvoicePreview": get_next_sequence_preview(db, settings_row.organization_id, "invoice"),
        "nextQuotationPreview": get_next_sequence_preview(db, settings_row.organization_id, "quotation"),
        "invoiceNextSequence": get_next_sequence_value(db, settings_row.organization_id, "invoice"),
        "quotationNextSequence": get_next_sequence_value(db, settings_row.organization_id, "quotation"),
    }


def _apply_business_profile_update(
    repo: OrgRepository,
    org_id: uuid.UUID,
    bp_in: BusinessProfileUpdateRequest,
    *,
    sync_org_name: bool = True,
) -> BusinessProfile:
    profile = repo.get_business_profile(org_id)
    if not profile:
        clean_state, state_code = resolve_state_and_code(bp_in.state or "Gujarat", bp_in.stateCode)
        initial_name = (bp_in.tradeName or bp_in.legalName or bp_in.businessName or "Business").strip()
        profile = BusinessProfile(
            organization_id=org_id,
            business_name=initial_name,
            legal_name=(bp_in.legalName or initial_name).strip(),
            trade_name=(bp_in.tradeName or initial_name).strip(),
            state=clean_state,
            state_code=state_code,
            default_place_of_supply=clean_state,
        )
        repo.db.add(profile)

    if bp_in.state is not None or bp_in.stateCode is not None:
        clean_state, state_code = resolve_state_and_code(
            bp_in.state if bp_in.state is not None else profile.state,
            bp_in.stateCode,
        )
        profile.state = clean_state
        profile.state_code = state_code

    effective_state = profile.state
    effective_state_code = profile.state_code

    effective_gstin = profile.gstin or ""
    if bp_in.gstin is not None:
        effective_gstin = validate_gstin(
            bp_in.gstin,
            expected_state=effective_state,
            expected_state_code=effective_state_code,
        )
        profile.gstin = effective_gstin

    if bp_in.pan is not None:
        profile.pan = validate_pan(bp_in.pan, gstin=effective_gstin)
    elif bp_in.gstin is not None and effective_gstin and not (profile.pan or "").strip():
        # Auto-populate embedded PAN when GSTIN is set and PAN isn't already explicitly stored
        profile.pan = effective_gstin[2:12]
    elif bp_in.gstin is not None and effective_gstin and (profile.pan or "").strip():
        validate_pan(profile.pan, gstin=effective_gstin)

    if bp_in.pincode is not None:
        profile.pincode = validate_pincode(bp_in.pincode)

    if bp_in.logoUrl is not None:
        profile.logo_url = validate_image_asset_url(bp_in.logoUrl, "Business logo")

    if bp_in.signatureUrl is not None:
        profile.signature_url = validate_image_asset_url(bp_in.signatureUrl, "Authorized signatory signature")

    if bp_in.defaultPlaceOfSupply is not None:
        clean_pos, _ = resolve_state_and_code(bp_in.defaultPlaceOfSupply)
        profile.default_place_of_supply = clean_pos

    simple_fields = {
        "businessType": "business_type",
        "phone": "phone",
        "email": "email",
        "website": "website",
        "address": "address",
        "city": "city",
        "upiId": "upi_id",
        "bankDetails": "bank_details",
        "defaultTerms": "default_terms",
        "authorizedSignatoryName": "authorized_signatory_name",
        "authorizedSignatoryDesignation": "authorized_signatory_designation",
    }
    for dto_key, attr in simple_fields.items():
        val = getattr(bp_in, dto_key)
        if val is not None:
            setattr(profile, attr, val.strip() if isinstance(val, str) else val)

    # Legal / trade / business name synchronization
    if bp_in.legalName is not None:
        profile.legal_name = bp_in.legalName.strip()
    if bp_in.tradeName is not None:
        profile.trade_name = bp_in.tradeName.strip()
    if bp_in.businessName is not None:
        cleaned = bp_in.businessName.strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="Business name cannot be empty.")
        profile.business_name = cleaned
        if bp_in.tradeName is None:
            profile.trade_name = cleaned
        if bp_in.legalName is None and not profile.legal_name:
            profile.legal_name = cleaned
    elif bp_in.tradeName is not None or bp_in.legalName is not None:
        preferred = (profile.trade_name or profile.legal_name or profile.business_name).strip()
        if preferred:
            profile.business_name = preferred

    if sync_org_name and (bp_in.businessName or bp_in.tradeName or bp_in.legalName):
        org = repo.get_organization(org_id)
        if org and bp_in.businessName:
            org.name = bp_in.businessName.strip()

    return profile


def list_organizations(db: Session, user: User) -> dict:
    repo = OrgRepository(db)
    rows = repo.get_user_organizations(user.id)
    return {
        "items": [
            {
                "id": str(org.id),
                "name": org.name,
                "slug": org.slug,
                "currency": org.currency,
                "created_at": org.created_at.isoformat(),
                "role": role,
            }
            for org, role in rows
        ]
    }


def create_organization(db: Session, user: User, payload: OrganizationCreateRequest) -> dict:
    clean_name = payload.name.strip()
    if len(clean_name) < 2:
        raise HTTPException(status_code=400, detail="Organization name is required.")

    clean_state, state_code = resolve_state_and_code(payload.state)
    clean_gstin = validate_gstin(payload.gstin, expected_state=clean_state, expected_state_code=state_code)

    org_id = uuid.uuid4()
    org = Organization(id=org_id, name=clean_name, slug=_slugify(clean_name, str(uuid.uuid4())[:6]), currency="INR")
    set_rls_context(db, org_id=org_id, user_id=user.id, mode="tenant")
    db.add(org)
    db.flush()

    db.add(OrganizationUser(organization_id=org.id, user_id=user.id, role="Owner"))
    db.add(
        BusinessProfile(
            organization_id=org.id,
            business_name=clean_name,
            legal_name=clean_name,
            trade_name=clean_name,
            business_type="Proprietorship",
            gstin=clean_gstin or None,
            pan=clean_gstin[2:12] if clean_gstin else None,
            state=clean_state,
            state_code=state_code,
            default_place_of_supply=clean_state,
            logo_url="/src/assets/images/shree_enterprises_logo_1794545384963.jpg",
            default_terms="Subject to local jurisdiction.",
        )
    )
    db.add(OrganizationSetting(organization_id=org.id))
    seed_default_template(db, org.id, user.id)
    write_audit_log(
        db,
        organization_id=org.id,
        user_id=user.id,
        action="organization.created",
        entity_type="organization",
        entity_id=org.id,
        metadata={"name": clean_name},
    )
    db.commit()
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "currency": org.currency,
        "role": "Owner",
    }


def list_members(db: Session, org_id: uuid.UUID) -> dict:
    repo = OrgRepository(db)
    rows = repo.get_members(org_id)
    return {
        "items": [
            {
                "id": str(m.id),
                "userId": str(u.id),
                "email": u.email,
                "fullName": u.full_name,
                "avatarUrl": u.avatar_url,
                "role": m.role,
                "created_at": m.created_at.isoformat(),
            }
            for m, u in rows
        ]
    }


def _lock_org_and_authorize_member_manager(
    db: Session, repo: OrgRepository, org_id: uuid.UUID, actor: User
) -> str:
    """Lock the organization, then re-read the active actor membership under that lock."""
    if not org_id or not getattr(actor, "id", None):
        raise HTTPException(status_code=403, detail="Active organization membership is required.")
    set_rls_context(db, org_id=org_id, user_id=actor.id, mode="tenant")
    if not repo.lock_organization(org_id):
        raise HTTPException(status_code=404, detail="Organization not found.")
    actor_role = repo.get_active_member_role(org_id, actor.id)
    if actor_role not in {"Owner", "Admin"}:
        raise HTTPException(status_code=403, detail="Owner or Admin membership is required.")
    return actor_role


def invite_member(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
    payload: MemberInviteRequest,
) -> dict:
    repo = OrgRepository(db)
    try:
        actor_role = _lock_org_and_authorize_member_manager(db, repo, org_id, actor)
        if payload.role == "Owner" and actor_role != "Owner":
            raise HTTPException(status_code=403, detail="Only an Owner can grant Owner access.")
        email = payload.email.strip().lower()
        if not email or "@" not in email:
            raise HTTPException(status_code=400, detail="Valid email is required.")

        with rls_context_scope(db, org_id=org_id, user_id=actor.id, mode="auth"):
            target_user = repo.get_user_by_email(email)

        now = datetime.now(timezone.utc)
        if not target_user:
            if repo.get_active_invitation(org_id, email, now):
                raise HTTPException(status_code=409, detail="A pending invitation already exists for this email.")
            invitation_id = uuid.uuid4()
            token = f"{org_id}.{invitation_id}.{secrets.token_urlsafe(32)}"
            expires_at = now + timedelta(days=7)
            invite = OrganizationInvitation(
                id=invitation_id,
                organization_id=org_id,
                email=email,
                role=payload.role,
                token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                expires_at=expires_at,
                created_by=actor.id,
            )
            db.add(invite)
            db.flush()
            write_audit_log(
                db,
                organization_id=org_id,
                user_id=actor.id,
                action="member.invitation_created",
                entity_type="organization_invitation",
                entity_id=invitation_id,
                metadata={"email": email, "role": payload.role, "expiresAt": expires_at.isoformat()},
            )
            db.commit()
            return {
                "status": "pending",
                "invitationId": str(invitation_id),
                "email": email,
                "role": payload.role,
                "expiresAt": expires_at.isoformat(),
                "invitationToken": token,
                "delivery": "manual",
                "message": "Email delivery is not configured. Copy and share this one-time invitation link.",
            }

        if not target_user.is_active:
            raise HTTPException(status_code=400, detail="An inactive account cannot be added to an organization.")
        if repo.get_membership(org_id, target_user.id):
            raise HTTPException(status_code=409, detail="User is already a member of this organization.")

        pending_invitation = repo.get_active_invitation(org_id, email, now)
        if pending_invitation:
            if pending_invitation.role == "Owner" and actor_role != "Owner":
                raise HTTPException(status_code=403, detail="Only an Owner can resolve a pending Owner invitation.")
            pending_invitation.revoked_at = now
            write_audit_log(
                db,
                organization_id=org_id,
                user_id=actor.id,
                action="member.invitation_revoked_by_direct_add",
                entity_type="organization_invitation",
                entity_id=pending_invitation.id,
                metadata={"email": email, "role": pending_invitation.role},
            )

        membership = OrganizationUser(
            organization_id=org_id,
            user_id=target_user.id,
            role=payload.role,
        )
        db.add(membership)
        db.flush()

        write_audit_log(
            db,
            organization_id=org_id,
            user_id=actor.id,
            action="member.invited",
            entity_type="organization_user",
            entity_id=membership.id,
            metadata={"email": target_user.email, "role": payload.role},
        )
        db.commit()
        return {
            "status": "added",
            "id": str(membership.id),
            "userId": str(target_user.id),
            "email": target_user.email,
            "fullName": target_user.full_name,
            "role": membership.role,
        }
    except Exception:
        db.rollback()
        raise


def list_pending_invitations(db: Session, org_id: uuid.UUID, actor: User) -> dict:
    repo = OrgRepository(db)
    _lock_org_and_authorize_member_manager(db, repo, org_id, actor)
    now = datetime.now(timezone.utc)
    return {"items": [
        {
            "id": str(invite.id),
            "email": invite.email,
            "role": invite.role,
            "createdAt": invite.created_at.isoformat(),
            "expiresAt": invite.expires_at.isoformat(),
        }
        for invite in repo.list_pending_invitations(org_id, now)
    ]}


def revoke_invitation(db: Session, org_id: uuid.UUID, invitation_id: uuid.UUID, actor: User) -> dict:
    repo = OrgRepository(db)
    try:
        actor_role = _lock_org_and_authorize_member_manager(db, repo, org_id, actor)
        invite = repo.get_invitation(org_id, invitation_id, for_update=True)
        if not invite or invite.accepted_at is not None or invite.revoked_at is not None:
            raise HTTPException(status_code=404, detail="Pending invitation not found.")
        if invite.role == "Owner" and actor_role != "Owner":
            raise HTTPException(status_code=403, detail="Only an Owner can revoke an Owner invitation.")
        invite.revoked_at = datetime.now(timezone.utc)
        write_audit_log(
            db,
            organization_id=org_id,
            user_id=actor.id,
            action="member.invitation_revoked",
            entity_type="organization_invitation",
            entity_id=invite.id,
            metadata={"email": invite.email, "role": invite.role},
        )
        db.commit()
        return {"revoked": True, "id": str(invite.id)}
    except Exception:
        db.rollback()
        raise


def accept_invitation(db: Session, actor: User, payload: InvitationAcceptRequest) -> dict:
    # Organization and invitation IDs are public selectors; the secret entropy
    # remains in the token hash and is never persisted in plaintext.
    try:
        org_text, invitation_text, secret = payload.token.split(".", 2)
        org_id = uuid.UUID(org_text)
        invitation_id = uuid.UUID(invitation_text)
        if len(secret) < 32:
            raise ValueError("malformed token")
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Invitation link is invalid or expired.")

    repo = OrgRepository(db)
    try:
        set_rls_context(db, org_id=org_id, user_id=actor.id, mode="tenant")
        if not repo.lock_organization(org_id):
            raise HTTPException(status_code=400, detail="Invitation link is invalid or expired.")
        token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
        invite = repo.get_invitation_for_acceptance(org_id, invitation_id, token_hash)
        now = datetime.now(timezone.utc)
        if not invite or invite.revoked_at is not None or invite.accepted_at is not None or invite.expires_at <= now:
            raise HTTPException(status_code=410, detail="Invitation link is invalid, expired, or already used.")
        if (actor.email or "").strip().lower() != invite.email:
            raise HTTPException(status_code=403, detail="Sign in or register with the email address this invitation was sent to.")
        if not actor.is_active:
            raise HTTPException(status_code=403, detail="Inactive accounts cannot accept organization invitations.")

        inviter_role = repo.get_active_member_role(org_id, invite.created_by) if invite.created_by else None
        if inviter_role not in {"Owner", "Admin"} or (invite.role == "Owner" and inviter_role != "Owner"):
            raise HTTPException(status_code=409, detail="The inviter no longer has permission to complete this invitation.")

        existing = repo.get_membership(org_id, actor.id)
        if existing:
            invite.accepted_at = now
            invite.accepted_by = actor.id
            write_audit_log(
                db, organization_id=org_id, user_id=actor.id,
                action="member.invitation_already_member", entity_type="organization_invitation",
                entity_id=invite.id, metadata={"role": invite.role},
            )
            db.commit()
            return {"status": "already_member", "organizationId": str(org_id), "role": existing.role}

        membership = OrganizationUser(organization_id=org_id, user_id=actor.id, role=invite.role)
        # Migration 0008 validates the original manager as the membership actor;
        # revalidate that manager above and keep acceptance audited as the invitee.
        with rls_context_scope(db, org_id=org_id, user_id=invite.created_by, mode="tenant"):
            db.add(membership)
            db.flush()
        invite.accepted_at = now
        invite.accepted_by = actor.id
        write_audit_log(
            db, organization_id=org_id, user_id=actor.id,
            action="member.invitation_accepted", entity_type="organization_user",
            entity_id=membership.id, metadata={"email": invite.email, "role": invite.role},
        )
        db.commit()
        return {"status": "accepted", "organizationId": str(org_id), "role": membership.role}
    except Exception:
        db.rollback()
        raise


def update_member_role(
    db: Session,
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: User,
    payload: MemberRoleUpdateRequest,
) -> dict:
    repo = OrgRepository(db)
    try:
        actor_role = _lock_org_and_authorize_member_manager(db, repo, org_id, actor)
        membership = repo.get_member_by_id(org_id, member_id)
        if not membership:
            raise HTTPException(status_code=404, detail="Member not found.")
        if payload.role == "Owner" and not membership.user.is_active:
            raise HTTPException(status_code=400, detail="An inactive user cannot become an Owner.")

        old_role = membership.role
        if actor_role != "Owner" and (old_role == "Owner" or payload.role == "Owner"):
            raise HTTPException(status_code=403, detail="Only an Owner can manage Owner assignments.")
        if old_role == "Owner" and payload.role != "Owner" and membership.user.is_active:
            if repo.count_active_owners(org_id) <= 1:
                raise HTTPException(status_code=409, detail="The organization must retain an active Owner.")

        membership.role = payload.role
        write_audit_log(
            db,
            organization_id=org_id,
            user_id=actor.id,
            action="member.role_updated",
            entity_type="organization_user",
            entity_id=membership.id,
            metadata={"role": payload.role},
        )
        db.commit()
        return {"id": str(membership.id), "role": membership.role}
    except Exception:
        db.rollback()
        raise


def get_business_profile(db: Session, org_id: uuid.UUID) -> dict:
    repo = OrgRepository(db)
    profile = repo.get_business_profile(org_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Business profile not found.")
    return _serialize_business_profile(profile)


def update_business_profile(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
    payload: BusinessProfileUpdateRequest,
) -> dict:
    repo = OrgRepository(db)
    profile = _apply_business_profile_update(repo, org_id, payload, sync_org_name=True)
    write_audit_log(
        db,
        organization_id=org_id,
        user_id=actor.id,
        action="business_profile.updated",
        entity_type="business_profile",
        entity_id=profile.id,
        metadata={"businessName": profile.business_name},
    )
    db.commit()
    db.refresh(profile)
    return _serialize_business_profile(profile)


def get_org_settings(db: Session, org_id: uuid.UUID) -> dict:
    repo = OrgRepository(db)
    org = repo.get_organization(org_id)
    profile = repo.get_business_profile(org_id)
    settings_row = repo.get_org_settings(org_id)
    audit_rows = repo.list_audit_logs(org_id, limit=30)

    return {
        "organization": (
            {
                "id": str(org.id),
                "name": org.name,
                "slug": org.slug,
                "currency": org.currency,
            }
            if org
            else None
        ),
        "businessProfile": _serialize_business_profile(profile),
        "settings": _serialize_org_settings(db, org, settings_row),
        "auditLogs": [
            {
                "id": str(log.id),
                "action": log.action,
                "entityType": log.entity_type,
                "entityId": log.entity_id,
                "metadata": log.metadata_json or {},
                "createdAt": log.created_at.isoformat(),
                "userName": user_name or "System",
            }
            for log, user_name in audit_rows
        ],
    }


def update_org_settings(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
    payload: OrgSettingsUpdateRequest,
) -> dict:
    repo = OrgRepository(db)
    org = repo.get_organization(org_id)

    if payload.businessProfile is not None:
        # Only overwrite org.name from businessProfile.businessName if settings.organizationName wasn't explicitly passed
        explicit_org_name = bool(payload.settings and payload.settings.organizationName)
        _apply_business_profile_update(
            repo,
            org_id,
            payload.businessProfile,
            sync_org_name=not explicit_org_name,
        )

    if payload.settings is not None:
        st_in = payload.settings
        if org:
            if st_in.organizationName is not None:
                clean_org = st_in.organizationName.strip()
                if len(clean_org) < 2:
                    raise HTTPException(status_code=400, detail="Organization name must be at least 2 characters.")
                org.name = clean_org
            if st_in.currency is not None:
                clean_curr = st_in.currency.strip().upper()
                if clean_curr not in {"INR", "USD", "EUR", "GBP", "AED", "SGD"}:
                    raise HTTPException(status_code=400, detail=f"Unsupported currency '{clean_curr}'.")
                org.currency = clean_curr

        settings_row = repo.get_org_settings_for_update(org_id)
        if not settings_row:
            settings_row = OrganizationSetting(organization_id=org_id)
            db.add(settings_row)

        if st_in.invoicePrefix is not None:
            clean_pfx = st_in.invoicePrefix.strip().upper()
            if not clean_pfx or len(clean_pfx) > 16:
                raise HTTPException(status_code=400, detail="Invoice prefix must be 1–16 characters.")
            settings_row.invoice_prefix = clean_pfx
        if st_in.invoiceSuffix is not None:
            settings_row.invoice_suffix = st_in.invoiceSuffix.strip()
        if st_in.invoiceNumberPattern is not None:
            try:
                settings_row.invoice_number_pattern = validate_number_pattern(st_in.invoiceNumberPattern)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if st_in.invoiceStartNumber is not None:
            settings_row.invoice_start_number = int(st_in.invoiceStartNumber)
        if st_in.invoicePadding is not None:
            settings_row.invoice_padding = int(st_in.invoicePadding)
        if st_in.quotationPrefix is not None:
            clean_qpfx = st_in.quotationPrefix.strip().upper()
            if not clean_qpfx or len(clean_qpfx) > 16:
                raise HTTPException(status_code=400, detail="Quotation prefix must be 1–16 characters.")
            settings_row.quotation_prefix = clean_qpfx
        if st_in.quotationSuffix is not None:
            settings_row.quotation_suffix = st_in.quotationSuffix.strip()
        if st_in.quotationNumberPattern is not None:
            try:
                settings_row.quotation_number_pattern = validate_number_pattern(st_in.quotationNumberPattern)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if st_in.quotationStartNumber is not None:
            settings_row.quotation_start_number = int(st_in.quotationStartNumber)
        if st_in.quotationPadding is not None:
            settings_row.quotation_padding = int(st_in.quotationPadding)
        if st_in.fiscalYearLabel is not None:
            clean_fy = st_in.fiscalYearLabel.strip()
            if not clean_fy or len(clean_fy) > 16:
                raise HTTPException(status_code=400, detail="Fiscal year label must be 1–16 characters.")
            settings_row.fiscal_year_label = clean_fy
        if st_in.defaultPaymentTerms is not None:
            terms = st_in.defaultPaymentTerms.strip() or "Net 15"
            settings_row.default_payment_terms = terms
            if st_in.defaultPaymentTermsDays is None and terms in PAYMENT_TERM_DAYS:
                settings_row.default_payment_terms_days = PAYMENT_TERM_DAYS[terms]
        if st_in.defaultPaymentTermsDays is not None:
            settings_row.default_payment_terms_days = int(st_in.defaultPaymentTermsDays)
        if st_in.defaultGstEnabled is not None:
            settings_row.default_gst_enabled = bool(st_in.defaultGstEnabled)
        if st_in.defaultGstRate is not None:
            settings_row.default_gst_rate = validate_gst_rate(st_in.defaultGstRate)
        if st_in.taxInclusiveDefault is not None:
            settings_row.tax_inclusive_default = bool(st_in.taxInclusiveDefault)
        if st_in.roundOffEnabled is not None:
            settings_row.round_off_enabled = bool(st_in.roundOffEnabled)
        if st_in.whatsappCountryCode is not None:
            settings_row.whatsapp_country_code = st_in.whatsappCountryCode.strip() or "91"
        if st_in.defaultDocumentNotes is not None:
            settings_row.default_document_notes = st_in.defaultDocumentNotes.strip()
        if st_in.showBankDetails is not None:
            settings_row.show_bank_details = bool(st_in.showBankDetails)
        if st_in.showUpiQr is not None:
            settings_row.show_upi_qr = bool(st_in.showUpiQr)
        if st_in.showSignature is not None:
            settings_row.show_signature = bool(st_in.showSignature)

        for doc_kind in ("invoice", "quotation"):
            prefix = getattr(settings_row, f"{doc_kind}_prefix")
            suffix = getattr(settings_row, f"{doc_kind}_suffix") or ""
            pattern = getattr(settings_row, f"{doc_kind}_number_pattern")
            start_number = getattr(settings_row, f"{doc_kind}_start_number")
            padding = getattr(settings_row, f"{doc_kind}_padding")
            try:
                validate_number_format(
                    pattern,
                    prefix=prefix,
                    suffix=suffix,
                    start_number=start_number,
                    padding=padding,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    write_audit_log(
        db,
        organization_id=org_id,
        user_id=actor.id,
        action="organization.settings_updated",
        entity_type="organization",
        entity_id=org_id,
        metadata={},
    )
    db.commit()
    return {
        "success": True,
        **get_org_settings(db, org_id),
    }
