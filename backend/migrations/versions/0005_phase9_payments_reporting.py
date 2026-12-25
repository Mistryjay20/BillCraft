"""Phase 9 Payment Tracking Ledger and Reporting Indexes."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_phase9_payments_reporting"
down_revision = "0004_phase8_quotation_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invoice_payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_date", sa.String(32), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("payment_method", sa.String(48), nullable=False, server_default="Bank Transfer"),
        sa.Column("reference_number", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="Posted"),
        sa.Column("recorded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reversal_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_ip_org_id", "invoice_payments", ["organization_id"])
    op.create_index("ix_ip_invoice_created", "invoice_payments", ["invoice_id", "created_at"])
    op.create_index("ix_ip_org_payment_date", "invoice_payments", ["organization_id", "payment_date"])
    op.create_index("ix_ip_org_status", "invoice_payments", ["organization_id", "status"])

    op.create_index("ix_invoices_org_issue_date", "invoices", ["organization_id", "issue_date"])
    op.create_index("ix_invoices_org_due_date", "invoices", ["organization_id", "due_date"])
    op.create_index("ix_quotations_org_issue_date", "quotations", ["organization_id", "issue_date"])
    op.create_index("ix_document_shares_org_created", "document_shares", ["organization_id", "created_at"])

    # Backfill existing non-zero invoice.amount_paid values into invoice_payments
    op.execute(
        """
        INSERT INTO invoice_payments (
            id, organization_id, invoice_id, payment_date, amount,
            payment_method, reference_number, notes, status, recorded_by, created_at, updated_at
        )
        SELECT
            md5(i.id::text || 'legacy_payment')::uuid,
            i.organization_id,
            i.id,
            i.issue_date,
            i.amount_paid,
            'Legacy Payment',
            NULL,
            'Migrated from prior invoice balance',
            'Posted',
            i.created_by,
            COALESCE(i.issued_at, i.created_at),
            CURRENT_TIMESTAMP
        FROM invoices i
        WHERE i.amount_paid > 0
          AND NOT EXISTS (
              SELECT 1 FROM invoice_payments p WHERE p.invoice_id = i.id
          )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_document_shares_org_created", table_name="document_shares")
    op.drop_index("ix_quotations_org_issue_date", table_name="quotations")
    op.drop_index("ix_invoices_org_due_date", table_name="invoices")
    op.drop_index("ix_invoices_org_issue_date", table_name="invoices")

    op.drop_index("ix_ip_org_status", table_name="invoice_payments")
    op.drop_index("ix_ip_org_payment_date", table_name="invoice_payments")
    op.drop_index("ix_ip_invoice_created", table_name="invoice_payments")
    op.drop_index("ix_ip_org_id", table_name="invoice_payments")
    op.drop_table("invoice_payments")
