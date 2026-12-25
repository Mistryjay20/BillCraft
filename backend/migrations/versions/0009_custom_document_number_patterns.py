"""Add per-organization custom invoice and quotation number formats.

Existing documents and sequence rows are intentionally left unchanged. A NULL
pattern preserves the legacy prefix/fiscal-year/padded-counter behavior.
"""

from alembic import op
import sqlalchemy as sa


revision = "0009_custom_document_number_patterns"
down_revision = "0008_owner_role_authorization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organization_settings",
        sa.Column("invoice_suffix", sa.String(length=32), nullable=False, server_default=""),
        schema="public",
    )
    op.add_column(
        "organization_settings",
        sa.Column("invoice_number_pattern", sa.String(length=128), nullable=True),
        schema="public",
    )
    op.add_column(
        "organization_settings",
        sa.Column("quotation_suffix", sa.String(length=32), nullable=False, server_default=""),
        schema="public",
    )
    op.add_column(
        "organization_settings",
        sa.Column("quotation_number_pattern", sa.String(length=128), nullable=True),
        schema="public",
    )


def downgrade() -> None:
    # Existing issued document numbers and sequence rows remain unchanged.
    op.drop_column("organization_settings", "quotation_number_pattern", schema="public")
    op.drop_column("organization_settings", "quotation_suffix", schema="public")
    op.drop_column("organization_settings", "invoice_number_pattern", schema="public")
    op.drop_column("organization_settings", "invoice_suffix", schema="public")
