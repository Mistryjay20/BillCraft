"""Phase 3 Master Data Management schema extensions on existing tables."""

from alembic import op
import sqlalchemy as sa

revision = "0003_phase3_master_data"
down_revision = "0002_phase2_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Module 1: Business Profile fields
    op.add_column("business_profiles", sa.Column("legal_name", sa.String(255), nullable=True))
    op.add_column("business_profiles", sa.Column("trade_name", sa.String(255), nullable=True))
    op.add_column(
        "business_profiles",
        sa.Column("business_type", sa.String(64), nullable=False, server_default="Proprietorship"),
    )
    op.add_column(
        "business_profiles",
        sa.Column("state_code", sa.String(4), nullable=False, server_default="24"),
    )
    op.add_column("business_profiles", sa.Column("default_place_of_supply", sa.String(100), nullable=True))
    op.add_column("business_profiles", sa.Column("authorized_signatory_name", sa.String(255), nullable=True))
    op.add_column("business_profiles", sa.Column("authorized_signatory_designation", sa.String(120), nullable=True))
    op.add_column("business_profiles", sa.Column("signature_url", sa.Text(), nullable=True))

    # Module 2: Organization & Document Settings fields
    op.add_column(
        "organization_settings",
        sa.Column("invoice_start_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("invoice_padding", sa.Integer(), nullable=False, server_default="4"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("quotation_start_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("quotation_padding", sa.Integer(), nullable=False, server_default="4"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("default_payment_terms", sa.String(64), nullable=False, server_default="Net 15"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("default_payment_terms_days", sa.Integer(), nullable=False, server_default="15"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("default_gst_rate", sa.Numeric(5, 2), nullable=False, server_default="18.00"),
    )
    op.add_column(
        "organization_settings",
        sa.Column("tax_inclusive_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("organization_settings", sa.Column("default_document_notes", sa.Text(), nullable=True))
    op.add_column(
        "organization_settings",
        sa.Column("show_bank_details", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "organization_settings",
        sa.Column("show_upi_qr", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "organization_settings",
        sa.Column("show_signature", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    # Module 3: Customer & Multiple Addresses fields
    op.add_column(
        "customers",
        sa.Column("customer_type", sa.String(32), nullable=False, server_default="Business"),
    )
    op.add_column(
        "customers",
        sa.Column("gst_registration_type", sa.String(32), nullable=False, server_default="Unregistered"),
    )
    op.add_column("customers", sa.Column("alternate_phone", sa.String(32), nullable=True))
    op.add_column("customers", sa.Column("alternate_email", sa.String(255), nullable=True))
    op.add_column("customers", sa.Column("pan", sa.String(32), nullable=True))
    op.add_column(
        "customers",
        sa.Column("state_code", sa.String(4), nullable=False, server_default="24"),
    )
    op.add_column("customers", sa.Column("notes", sa.Text(), nullable=True))

    op.add_column("customer_addresses", sa.Column("label", sa.String(120), nullable=True))
    op.add_column("customer_addresses", sa.Column("state_code", sa.String(4), nullable=True))
    op.add_column("customer_addresses", sa.Column("contact_person", sa.String(255), nullable=True))
    op.add_column("customer_addresses", sa.Column("phone", sa.String(32), nullable=True))

    # Module 4: Product Categories & Product/Service fields
    op.add_column("product_categories", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "product_categories",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )

    op.add_column(
        "products",
        sa.Column("item_type", sa.String(16), nullable=False, server_default="product"),
    )
    op.add_column("products", sa.Column("purchase_price", sa.Numeric(14, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "purchase_price")
    op.drop_column("products", "item_type")

    op.drop_column("product_categories", "created_at")
    op.drop_column("product_categories", "description")

    op.drop_column("customer_addresses", "phone")
    op.drop_column("customer_addresses", "contact_person")
    op.drop_column("customer_addresses", "state_code")
    op.drop_column("customer_addresses", "label")

    op.drop_column("customers", "notes")
    op.drop_column("customers", "state_code")
    op.drop_column("customers", "pan")
    op.drop_column("customers", "alternate_email")
    op.drop_column("customers", "alternate_phone")
    op.drop_column("customers", "gst_registration_type")
    op.drop_column("customers", "customer_type")

    op.drop_column("organization_settings", "show_signature")
    op.drop_column("organization_settings", "show_upi_qr")
    op.drop_column("organization_settings", "show_bank_details")
    op.drop_column("organization_settings", "default_document_notes")
    op.drop_column("organization_settings", "tax_inclusive_default")
    op.drop_column("organization_settings", "default_gst_rate")
    op.drop_column("organization_settings", "default_payment_terms_days")
    op.drop_column("organization_settings", "default_payment_terms")
    op.drop_column("organization_settings", "quotation_padding")
    op.drop_column("organization_settings", "quotation_start_number")
    op.drop_column("organization_settings", "invoice_padding")
    op.drop_column("organization_settings", "invoice_start_number")

    op.drop_column("business_profiles", "signature_url")
    op.drop_column("business_profiles", "authorized_signatory_designation")
    op.drop_column("business_profiles", "authorized_signatory_name")
    op.drop_column("business_profiles", "default_place_of_supply")
    op.drop_column("business_profiles", "state_code")
    op.drop_column("business_profiles", "business_type")
    op.drop_column("business_profiles", "trade_name")
    op.drop_column("business_profiles", "legal_name")
