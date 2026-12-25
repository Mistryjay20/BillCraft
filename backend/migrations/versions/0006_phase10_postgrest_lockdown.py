"""Phase 10 Step 5B Stage 1 — PostgREST Database Lockdown (Layer 1).

Protects all 26 public schema tables (25 BillCraft application tables + alembic_version)
from unauthorized Supabase Data API (PostgREST) access while preserving the existing
FastAPI application, PostgreSQL migration ownership, and Supabase Storage permissions.

Strictly Layer 1 only:
- Enables PostgreSQL Row Level Security (RLS) on all 26 public tables with zero
  permissive policies for `anon` or `authenticated` (default-deny).
- Revokes table, sequence, and function privileges in `public` from `PUBLIC`, `anon`,
  `authenticated`, and `service_role`.
- Revokes explicit `public` schema grants from `anon` and `authenticated` (without
  revoking `PUBLIC` schema usage needed by Supabase platform roles or altering
  `storage`, `auth`, or `extensions` schemas).
- Updates `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public` so future
  migrations do not silently grant table/sequence/function privileges to PostgREST roles.
- Adds the missing `ix_customer_addresses_customer_id` index.
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_phase10_postgrest_lockdown"
down_revision = "0005_phase9_payments_reporting"
branch_labels = None
depends_on = None

PROTECTED_TABLES: tuple[str, ...] = (
    "alembic_version",
    "audit_logs",
    "business_profiles",
    "customer_addresses",
    "customers",
    "document_files",
    "document_sequences",
    "document_shares",
    "invoice_items",
    "invoice_payments",
    "invoice_tax_breakdowns",
    "invoices",
    "organization_settings",
    "organization_users",
    "organizations",
    "product_categories",
    "products",
    "quotation_items",
    "quotation_responses",
    "quotation_share_links",
    "quotation_status_history",
    "quotations",
    "refresh_tokens",
    "template_versions",
    "templates",
    "users",
)


def upgrade() -> None:
    # 1. Add missing index on customer_addresses(customer_id) for parent-lookup performance
    op.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_customer_addresses_customer_id "
            "ON public.customer_addresses (customer_id)"
        )
    )

    # 2. Enable RLS on all 25 BillCraft application tables + alembic_version
    #    (no permissive policies created for anon/authenticated -> default-deny)
    for table_name in PROTECTED_TABLES:
        op.execute(sa.text(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY'))

    # 3. Revoke public table/sequence/function privileges from PUBLIC and explicit CREATE on public
    op.execute(sa.text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC"))
    op.execute(
        sa.text(
            "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
            "REVOKE ALL ON TABLES FROM PUBLIC"
        )
    )
    op.execute(
        sa.text(
            "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
            "REVOKE ALL ON SEQUENCES FROM PUBLIC"
        )
    )
    op.execute(
        sa.text(
            "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
            "REVOKE ALL ON FUNCTIONS FROM PUBLIC"
        )
    )

    # 4. Conditionally lock down Supabase PostgREST roles (portable to local PostgreSQL where
    #    anon/authenticated/service_role do not exist). Touches ONLY schema `public`.
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                r TEXT;
            BEGIN
                FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
                        EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
                        EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON TABLES FROM %I',
                            r
                        );
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I',
                            r
                        );
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %I',
                            r
                        );
                    END IF;
                END LOOP;

                -- Revoke explicit public schema privileges from anon and authenticated
                FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('REVOKE ALL ON SCHEMA public FROM %I', r);
                    END IF;
                END LOOP;
            END
            $$;
            """
        )
    )


def downgrade() -> None:
    # 1. Restore pre-0006 Supabase PostgREST role grants in schema `public` (non-destructive)
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                r TEXT;
            BEGIN
                FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', r);
                    END IF;
                END LOOP;

                FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('GRANT ALL ON ALL TABLES IN SCHEMA public TO %I', r);
                        EXECUTE format('GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO %I', r);
                        EXECUTE format('GRANT ALL ON ALL FUNCTIONS IN SCHEMA public TO %I', r);
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO %I',
                            r
                        );
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO %I',
                            r
                        );
                        EXECUTE format(
                            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO %I',
                            r
                        );
                    END IF;
                END LOOP;
            END
            $$;
            """
        )
    )

    # 2. Disable RLS on all 26 public tables
    for table_name in reversed(PROTECTED_TABLES):
        op.execute(sa.text(f'ALTER TABLE public."{table_name}" DISABLE ROW LEVEL SECURITY'))

    # 3. Drop the added index
    op.execute(sa.text("DROP INDEX IF EXISTS public.ix_customer_addresses_customer_id"))
