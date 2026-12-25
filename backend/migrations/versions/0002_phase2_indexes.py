"""Phase 2 performance indexes for tenant-scoped catalog, template, quotation, and audit queries."""

from alembic import op

revision = "0002_phase2_indexes"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("idx_templates_org_archived", "templates", ["organization_id", "is_archived"])
    op.create_index("idx_customers_org_archived", "customers", ["organization_id", "is_archived"])
    op.create_index("idx_products_org_archived", "products", ["organization_id", "is_archived"])
    op.create_index("idx_quotations_org_status", "quotations", ["organization_id", "status"])
    op.create_index("idx_audit_logs_org_created", "audit_logs", ["organization_id", "created_at"])
    op.create_index("idx_document_files_org_doc", "document_files", ["organization_id", "document_id"])


def downgrade() -> None:
    op.drop_index("idx_document_files_org_doc", table_name="document_files")
    op.drop_index("idx_audit_logs_org_created", table_name="audit_logs")
    op.drop_index("idx_quotations_org_status", table_name="quotations")
    op.drop_index("idx_products_org_archived", table_name="products")
    op.drop_index("idx_customers_org_archived", table_name="customers")
    op.drop_index("idx_templates_org_archived", table_name="templates")
