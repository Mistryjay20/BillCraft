"""Add expiring, one-time organization invitations.

Invitation tokens are not persisted in plaintext. Apply this migration only after
the existing 0008 and 0009 revisions have been reviewed and applied separately.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0010_pending_organization_invitations"
down_revision = "0009_custom_document_number_patterns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organization_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("public.organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("public.users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("accepted_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("public.users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('Owner', 'Admin', 'Staff', 'Viewer')", name="ck_org_invitation_role"),
        schema="public",
    )
    op.create_index("ix_organization_invitations_organization_id", "organization_invitations", ["organization_id"], schema="public")
    op.create_index(
        "ix_org_invitation_pending_email",
        "organization_invitations",
        ["organization_id", "email"],
        unique=False,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
        schema="public",
    )
    op.execute(sa.text("ALTER TABLE public.organization_invitations ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE public.organization_invitations FORCE ROW LEVEL SECURITY"))
    op.execute(sa.text("REVOKE ALL ON TABLE public.organization_invitations FROM PUBLIC, anon, authenticated, service_role"))
    op.execute(sa.text("""
        CREATE POLICY rls_organization_invitations_tenant
        ON public.organization_invitations
        TO billcraft_app
        USING (organization_id = app_security.current_org_id())
        WITH CHECK (organization_id = app_security.current_org_id())
    """))
    op.execute(sa.text("GRANT SELECT, INSERT, UPDATE, DELETE ON public.organization_invitations TO billcraft_app"))


def downgrade() -> None:
    # This removes outstanding invitation records and invalidates their links.
    op.drop_table("organization_invitations", schema="public")
