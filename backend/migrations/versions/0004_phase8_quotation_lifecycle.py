"""Phase 8 Quotation Management & Business Lifecycle schema extensions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_phase8_quotation_lifecycle"
down_revision = "0003_phase3_master_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quotations", sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotations", sa.Column("cancellation_reason", sa.Text(), nullable=True))
    op.add_column("quotations", sa.Column("follow_up_date", sa.String(32), nullable=True))
    op.add_column("quotations", sa.Column("follow_up_notes", sa.Text(), nullable=True))
    op.add_column("quotations", sa.Column("last_follow_up_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "quotations",
        sa.Column("follow_up_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("quotations", sa.Column("customer_response_status", sa.String(32), nullable=True))
    op.add_column("quotations", sa.Column("last_customer_response_at", sa.DateTime(timezone=True), nullable=True))

    op.create_index("ix_quotations_org_status", "quotations", ["organization_id", "status"])
    op.create_index("ix_quotations_org_valid_until", "quotations", ["organization_id", "valid_until"])
    op.create_index("ix_quotations_org_follow_up_date", "quotations", ["organization_id", "follow_up_date"])

    op.create_table(
        "quotation_status_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quotation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(48), nullable=False, server_default="status_changed"),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=True),
        sa.Column("changed_by_type", sa.String(32), nullable=False, server_default="user"),
        sa.Column("changed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_name", sa.String(255), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_qsh_org_id", "quotation_status_history", ["organization_id"])
    op.create_index("ix_qsh_quotation_created", "quotation_status_history", ["quotation_id", "created_at"])

    op.create_table(
        "quotation_share_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quotation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("token_preview", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("allow_pdf_download", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_qsl_org_id", "quotation_share_links", ["organization_id"])
    op.create_index("ix_qsl_token_hash", "quotation_share_links", ["token_hash"], unique=True)
    op.create_index("ix_qsl_quotation_created", "quotation_share_links", ["quotation_id", "created_at"])

    op.create_table(
        "quotation_responses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quotation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("share_link_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("quotation_share_links.id", ondelete="SET NULL"), nullable=True),
        sa.Column("response_type", sa.String(32), nullable=False),
        sa.Column("responder_name", sa.String(255), nullable=False),
        sa.Column("responder_email", sa.String(255), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("request_metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_qr_org_id", "quotation_responses", ["organization_id"])
    op.create_index("ix_qr_quotation_responded", "quotation_responses", ["quotation_id", "responded_at"])


def downgrade() -> None:
    op.drop_index("ix_qr_quotation_responded", table_name="quotation_responses")
    op.drop_index("ix_qr_org_id", table_name="quotation_responses")
    op.drop_table("quotation_responses")

    op.drop_index("ix_qsl_quotation_created", table_name="quotation_share_links")
    op.drop_index("ix_qsl_token_hash", table_name="quotation_share_links")
    op.drop_index("ix_qsl_org_id", table_name="quotation_share_links")
    op.drop_table("quotation_share_links")

    op.drop_index("ix_qsh_quotation_created", table_name="quotation_status_history")
    op.drop_index("ix_qsh_org_id", table_name="quotation_status_history")
    op.drop_table("quotation_status_history")

    op.drop_index("ix_quotations_org_follow_up_date", table_name="quotations")
    op.drop_index("ix_quotations_org_valid_until", table_name="quotations")
    op.drop_index("ix_quotations_org_status", table_name="quotations")

    op.drop_column("quotations", "last_customer_response_at")
    op.drop_column("quotations", "customer_response_status")
    op.drop_column("quotations", "follow_up_count")
    op.drop_column("quotations", "last_follow_up_at")
    op.drop_column("quotations", "follow_up_notes")
    op.drop_column("quotations", "follow_up_date")
    op.drop_column("quotations", "cancellation_reason")
    op.drop_column("quotations", "converted_at")
    op.drop_column("quotations", "cancelled_at")
    op.drop_column("quotations", "expired_at")
    op.drop_column("quotations", "rejected_at")
    op.drop_column("quotations", "accepted_at")
    op.drop_column("quotations", "sent_at")
