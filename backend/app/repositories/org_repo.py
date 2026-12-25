"""Organization, User, Membership, BusinessProfile, Settings, and AuditLog data access."""

from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    AuditLog,
    BusinessProfile,
    Organization,
    OrganizationInvitation,
    OrganizationSetting,
    OrganizationUser,
    RefreshToken,
    User,
)


class OrgRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_user_by_email(self, email: str) -> User | None:
        return self.db.execute(
            select(User).where(func.lower(User.email) == email.strip().lower())
        ).scalar_one_or_none()

    def get_user_by_id(self, user_id: UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_user_organizations(self, user_id: UUID) -> list[tuple[Organization, str]]:
        rows = self.db.execute(
            select(Organization, OrganizationUser.role)
            .join(OrganizationUser, OrganizationUser.organization_id == Organization.id)
            .where(OrganizationUser.user_id == user_id)
            .order_by(Organization.created_at.asc())
        ).all()
        return [(org, role) for org, role in rows]

    def get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        return self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        ).scalar_one_or_none()

    def revoke_all_user_refresh_tokens(self, user_id: UUID, revoked_at) -> int:
        tokens = list(
            self.db.scalars(
                select(RefreshToken).where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.revoked_at.is_(None),
                )
            ).all()
        )
        for t in tokens:
            t.revoked_at = revoked_at
        return len(tokens)

    def get_members(self, organization_id: UUID) -> list[tuple[OrganizationUser, User]]:
        rows = self.db.execute(
            select(OrganizationUser, User)
            .join(User, User.id == OrganizationUser.user_id)
            .where(OrganizationUser.organization_id == organization_id)
            .order_by(OrganizationUser.created_at.asc())
        ).all()
        return [(m, u) for m, u in rows]

    def get_membership(self, organization_id: UUID, user_id: UUID) -> OrganizationUser | None:
        return self.db.execute(
            select(OrganizationUser).where(
                OrganizationUser.organization_id == organization_id,
                OrganizationUser.user_id == user_id,
            )
        ).scalar_one_or_none()

    def get_active_invitation(self, organization_id: UUID, email: str, now) -> OrganizationInvitation | None:
        return self.db.execute(
            select(OrganizationInvitation).where(
                OrganizationInvitation.organization_id == organization_id,
                OrganizationInvitation.email == email,
                OrganizationInvitation.accepted_at.is_(None),
                OrganizationInvitation.revoked_at.is_(None),
                OrganizationInvitation.expires_at > now,
            ).with_for_update()
        ).scalar_one_or_none()

    def list_pending_invitations(self, organization_id: UUID, now) -> list[OrganizationInvitation]:
        return list(self.db.scalars(
            select(OrganizationInvitation)
            .where(
                OrganizationInvitation.organization_id == organization_id,
                OrganizationInvitation.accepted_at.is_(None),
                OrganizationInvitation.revoked_at.is_(None),
                OrganizationInvitation.expires_at > now,
            )
            .order_by(OrganizationInvitation.created_at.desc())
        ).all())

    def get_invitation(self, organization_id: UUID, invitation_id: UUID, *, for_update: bool = False) -> OrganizationInvitation | None:
        stmt = select(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.id == invitation_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.execute(stmt).scalar_one_or_none()

    def get_invitation_for_acceptance(self, organization_id: UUID, invitation_id: UUID, token_hash: str) -> OrganizationInvitation | None:
        return self.db.execute(
            select(OrganizationInvitation).where(
                OrganizationInvitation.organization_id == organization_id,
                OrganizationInvitation.id == invitation_id,
                OrganizationInvitation.token_hash == token_hash,
            ).with_for_update()
        ).scalar_one_or_none()

    def lock_organization(self, organization_id: UUID) -> Organization | None:
        """Serialize membership mutations for one organization until transaction end."""
        return self.db.execute(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()

    def get_active_member_role(self, organization_id: UUID, user_id: UUID) -> str | None:
        return self.db.execute(
            select(OrganizationUser.role)
            .join(User, User.id == OrganizationUser.user_id)
            .where(
                OrganizationUser.organization_id == organization_id,
                OrganizationUser.user_id == user_id,
                User.is_active.is_(True),
            )
        ).scalar_one_or_none()

    def count_active_owners(self, organization_id: UUID) -> int:
        return int(
            self.db.execute(
                select(func.count())
                .select_from(OrganizationUser)
                .join(User, User.id == OrganizationUser.user_id)
                .where(
                    OrganizationUser.organization_id == organization_id,
                    OrganizationUser.role == "Owner",
                    User.is_active.is_(True),
                )
            ).scalar_one()
        )

    def get_member_by_id(self, organization_id: UUID, member_id: UUID) -> OrganizationUser | None:
        return self.db.execute(
            select(OrganizationUser).where(
                OrganizationUser.id == member_id,
                OrganizationUser.organization_id == organization_id,
            ).with_for_update()
        ).scalar_one_or_none()

    def get_organization(self, organization_id: UUID) -> Organization | None:
        return self.db.get(Organization, organization_id)

    def get_business_profile(self, organization_id: UUID) -> BusinessProfile | None:
        return self.db.execute(
            select(BusinessProfile).where(BusinessProfile.organization_id == organization_id)
        ).scalar_one_or_none()

    def get_org_settings(self, organization_id: UUID) -> OrganizationSetting | None:
        return self.db.execute(
            select(OrganizationSetting).where(OrganizationSetting.organization_id == organization_id)
        ).scalar_one_or_none()

    def get_org_settings_for_update(self, organization_id: UUID) -> OrganizationSetting | None:
        """Lock the stable organization numbering/settings row for this transaction."""
        row = self.db.execute(
            select(OrganizationSetting)
            .where(OrganizationSetting.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            # Keep first-time settings creation synchronized with document number allocation.
            org = self.db.execute(
                select(Organization).where(Organization.id == organization_id).with_for_update()
            ).scalar_one_or_none()
            if org is None:
                return None
            row = self.db.execute(
                select(OrganizationSetting)
                .where(OrganizationSetting.organization_id == organization_id)
                .with_for_update()
            ).scalar_one_or_none()
        return row

    def list_audit_logs(self, organization_id: UUID, limit: int = 30) -> list[tuple[AuditLog, str | None]]:
        rows = self.db.execute(
            select(AuditLog, User.full_name)
            .outerjoin(User, User.id == AuditLog.user_id)
            .where(AuditLog.organization_id == organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        ).all()
        return [(log, name) for log, name in rows]
