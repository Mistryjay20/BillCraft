"""Phase 10 Step 5B Stage 2A — Restricted Backend Role (billcraft_app) & Multi-Tenant RLS Policies.

Creates the dedicated least-privilege PostgreSQL runtime role `billcraft_app`
(LOGIN, NOBYPASSRLS, NOCREATEDB, NOCREATEROLE, NOSUPERUSER, NOINHERIT),
defines private transaction-context helper functions in schema `app_security`,
applies least-privilege table grants across the 25 BillCraft application tables
(zero access to `alembic_version`), and installs database-enforced multi-tenant
RLS policies scoped strictly `TO billcraft_app`.

Preserves all Stage 1 protections:
- RLS stays enabled on all 26 `public` tables.
- Zero permissive policies are created for `anon` or `authenticated`.
- `storage`, `auth`, and `extensions` schemas remain untouched.
- No password is hardcoded in this migration; set/rotate the `billcraft_app`
  login credential out-of-band via `ALTER ROLE billcraft_app WITH PASSWORD ...`.
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_phase10_billcraft_app_rls"
down_revision = "0006_phase10_postgrest_lockdown"
branch_labels = None
depends_on = None

# Privilege tiers for billcraft_app (all 25 application tables; alembic_version gets NONE)
SIUD_TABLES: tuple[str, ...] = (
    "organization_users",
    "templates",
    "template_versions",
    "customers",
    "customer_addresses",
    "product_categories",
    "products",
    "invoices",
    "invoice_items",
    "invoice_tax_breakdowns",
    "quotations",
    "quotation_items",
    "document_files",
)

SIU_NO_DELETE_TABLES: tuple[str, ...] = (
    "users",
    "refresh_tokens",
    "organizations",
    "business_profiles",
    "organization_settings",
    "document_sequences",
    "invoice_payments",
    "quotation_share_links",
)

APPEND_ONLY_SI_TABLES: tuple[str, ...] = (
    "audit_logs",
    "quotation_status_history",
    "quotation_responses",
    "document_shares",
)

# Direct organization_id tenant tables with standard org isolation
DIRECT_ORG_SIUD_TABLES: tuple[str, ...] = (
    "templates",
    "customers",
    "product_categories",
    "products",
    "invoices",
    "quotations",
    "document_files",
)

DIRECT_ORG_SIU_TABLES: tuple[str, ...] = (
    "business_profiles",
    "organization_settings",
    "document_sequences",
    "invoice_payments",
)

DIRECT_ORG_SI_TABLES: tuple[str, ...] = (
    "audit_logs",
    "quotation_status_history",
    "quotation_responses",
    "document_shares",
)

# Child tables without direct organization_id: (table_name, parent_table, fk_column)
CHILD_ORG_TABLES: tuple[tuple[str, str, str], ...] = (
    ("template_versions", "templates", "template_id"),
    ("customer_addresses", "customers", "customer_id"),
    ("invoice_items", "invoices", "invoice_id"),
    ("invoice_tax_breakdowns", "invoices", "invoice_id"),
    ("quotation_items", "quotations", "quotation_id"),
)


def _create_policy(
    table: str,
    name: str,
    cmd: str,
    using_expr: str | None = None,
    check_expr: str | None = None,
) -> None:
    op.execute(sa.text(f'DROP POLICY IF EXISTS "{name}" ON public."{table}"'))
    clauses = [f'CREATE POLICY "{name}" ON public."{table}" FOR {cmd} TO billcraft_app']
    if using_expr is not None:
        clauses.append(f"USING ({using_expr})")
    if check_expr is not None:
        clauses.append(f"WITH CHECK ({check_expr})")
    op.execute(sa.text(" ".join(clauses)))


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # 1. Create restricted runtime role `billcraft_app` (no hardcoded password)
    # -------------------------------------------------------------------------
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'billcraft_app') THEN
                    CREATE ROLE billcraft_app WITH
                        LOGIN
                        NOSUPERUSER
                        NOCREATEDB
                        NOCREATEROLE
                        NOINHERIT
                        NOBYPASSRLS;
                ELSE
                    ALTER ROLE billcraft_app WITH
                        LOGIN
                        NOSUPERUSER
                        NOCREATEDB
                        NOCREATEROLE
                        NOINHERIT
                        NOBYPASSRLS;
                END IF;
            END
            $$;
            """
        )
    )

    # -------------------------------------------------------------------------
    # 2. Private `app_security` schema & transaction-context helper functions
    #    (Never exposed through PostgREST `public` schema)
    # -------------------------------------------------------------------------
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS app_security"))
    op.execute(sa.text("REVOKE ALL ON SCHEMA app_security FROM PUBLIC"))
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                r TEXT;
            BEGIN
                FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('REVOKE ALL ON SCHEMA app_security FROM %I', r);
                    END IF;
                END LOOP;
            END
            $$;
            """
        )
    )
    op.execute(sa.text("GRANT USAGE ON SCHEMA app_security TO billcraft_app"))

    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION app_security.current_org_id()
            RETURNS uuid
            LANGUAGE sql
            STABLE
            SET search_path = pg_catalog
            AS $$
                SELECT CASE
                    WHEN NULLIF(current_setting('app.current_org_id', true), '') ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                    THEN NULLIF(current_setting('app.current_org_id', true), '')::uuid
                    ELSE NULL
                END;
            $$;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION app_security.current_user_id()
            RETURNS uuid
            LANGUAGE sql
            STABLE
            SET search_path = pg_catalog
            AS $$
                SELECT CASE
                    WHEN NULLIF(current_setting('app.current_user_id', true), '') ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                    THEN NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    ELSE NULL
                END;
            $$;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION app_security.context_mode()
            RETURNS text
            LANGUAGE sql
            STABLE
            SET search_path = pg_catalog
            AS $$
                SELECT COALESCE(NULLIF(current_setting('app.context_mode', true), ''), 'tenant');
            $$;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION app_security.public_token_hash()
            RETURNS text
            LANGUAGE sql
            STABLE
            SET search_path = pg_catalog
            AS $$
                SELECT NULLIF(current_setting('app.public_token_hash', true), '');
            $$;
            """
        )
    )

    op.execute(sa.text("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app_security FROM PUBLIC"))
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                r TEXT;
            BEGIN
                FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                        EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app_security FROM %I', r);
                    END IF;
                END LOOP;
            END
            $$;
            """
        )
    )
    op.execute(sa.text("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA app_security TO billcraft_app"))

    # -------------------------------------------------------------------------
    # 3. Least-privilege grants for `billcraft_app` on `public` schema & tables
    # -------------------------------------------------------------------------
    op.execute(sa.text("REVOKE ALL ON SCHEMA public FROM billcraft_app"))
    op.execute(sa.text("GRANT USAGE ON SCHEMA public TO billcraft_app"))
    op.execute(sa.text("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM billcraft_app"))
    op.execute(sa.text("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM billcraft_app"))
    op.execute(sa.text("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM billcraft_app"))

    for tbl in SIUD_TABLES:
        op.execute(sa.text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON public."{tbl}" TO billcraft_app'))

    for tbl in SIU_NO_DELETE_TABLES:
        op.execute(sa.text(f'GRANT SELECT, INSERT, UPDATE ON public."{tbl}" TO billcraft_app'))

    for tbl in APPEND_ONLY_SI_TABLES:
        op.execute(sa.text(f'GRANT SELECT, INSERT ON public."{tbl}" TO billcraft_app'))

    # Explicitly verify zero privileges on alembic_version
    op.execute(sa.text('REVOKE ALL ON public."alembic_version" FROM billcraft_app'))

    # -------------------------------------------------------------------------
    # 4. RLS Policies for all 25 application tables (TO billcraft_app ONLY)
    # -------------------------------------------------------------------------

    # 4A. Direct organization_id mutable tables (SELECT, INSERT, UPDATE, DELETE)
    org_expr = "organization_id = app_security.current_org_id()"
    for tbl in DIRECT_ORG_SIUD_TABLES:
        _create_policy(tbl, f"rls_{tbl}_select", "SELECT", using_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_insert", "INSERT", check_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_update", "UPDATE", using_expr=org_expr, check_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_delete", "DELETE", using_expr=org_expr)

    # 4B. Direct organization_id non-deletable tables (SELECT, INSERT, UPDATE)
    #     Includes business_profiles, organization_settings, document_sequences, invoice_payments
    for tbl in DIRECT_ORG_SIU_TABLES:
        _create_policy(tbl, f"rls_{tbl}_select", "SELECT", using_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_insert", "INSERT", check_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_update", "UPDATE", using_expr=org_expr, check_expr=org_expr)

    # 4C. Direct organization_id append-only tables (SELECT, INSERT only)
    #     audit_logs, quotation_status_history, quotation_responses, document_shares
    for tbl in DIRECT_ORG_SI_TABLES:
        _create_policy(tbl, f"rls_{tbl}_select", "SELECT", using_expr=org_expr)
        _create_policy(tbl, f"rls_{tbl}_insert", "INSERT", check_expr=org_expr)

    # 4D. Nested child tables without direct organization_id
    for child_tbl, parent_tbl, fk_col in CHILD_ORG_TABLES:
        parent_check = (
            f'EXISTS (SELECT 1 FROM public."{parent_tbl}" p '
            f'WHERE p.id = "{child_tbl}"."{fk_col}" '
            f"AND p.organization_id = app_security.current_org_id())"
        )
        _create_policy(child_tbl, f"rls_{child_tbl}_select", "SELECT", using_expr=parent_check)
        _create_policy(child_tbl, f"rls_{child_tbl}_insert", "INSERT", check_expr=parent_check)
        _create_policy(child_tbl, f"rls_{child_tbl}_update", "UPDATE", using_expr=parent_check, check_expr=parent_check)
        _create_policy(child_tbl, f"rls_{child_tbl}_delete", "DELETE", using_expr=parent_check)

    # 4E. quotation_share_links (tenant scoped + single-row public token lookup)
    share_link_access = (
        "organization_id = app_security.current_org_id() "
        "OR ("
        "app_security.context_mode() = 'public_quotation' "
        "AND app_security.public_token_hash() IS NOT NULL "
        "AND token_hash = app_security.public_token_hash()"
        ")"
    )
    _create_policy("quotation_share_links", "rls_quotation_share_links_select", "SELECT", using_expr=share_link_access)
    _create_policy("quotation_share_links", "rls_quotation_share_links_insert", "INSERT", check_expr=org_expr)
    _create_policy(
        "quotation_share_links",
        "rls_quotation_share_links_update",
        "UPDATE",
        using_expr=share_link_access,
        check_expr=share_link_access,
    )

    # 4F. organization_users (membership resolution, org switching, member management)
    _create_policy(
        "organization_users",
        "rls_organization_users_select",
        "SELECT",
        using_expr=(
            "user_id = app_security.current_user_id() "
            "OR organization_id = app_security.current_org_id() "
            "OR app_security.context_mode() = 'auth'"
        ),
    )
    _create_policy(
        "organization_users",
        "rls_organization_users_insert",
        "INSERT",
        check_expr=(
            "organization_id = app_security.current_org_id() "
            "OR app_security.context_mode() = 'auth'"
        ),
    )
    _create_policy(
        "organization_users",
        "rls_organization_users_update",
        "UPDATE",
        using_expr=org_expr,
        check_expr=org_expr,
    )
    _create_policy(
        "organization_users",
        "rls_organization_users_delete",
        "DELETE",
        using_expr=org_expr,
    )

    # 4G. organizations (user's own orgs, active org, auth registration, org creation)
    _create_policy(
        "organizations",
        "rls_organizations_select",
        "SELECT",
        using_expr=(
            "id = app_security.current_org_id() "
            "OR app_security.context_mode() = 'auth' "
            "OR EXISTS ("
            "SELECT 1 FROM public.organization_users ou "
            "WHERE ou.organization_id = organizations.id "
            "AND ou.user_id = app_security.current_user_id()"
            ")"
        ),
    )
    _create_policy(
        "organizations",
        "rls_organizations_insert",
        "INSERT",
        check_expr="app_security.context_mode() = 'auth' OR app_security.current_user_id() IS NOT NULL",
    )
    _create_policy(
        "organizations",
        "rls_organizations_update",
        "UPDATE",
        using_expr="id = app_security.current_org_id()",
        check_expr="id = app_security.current_org_id()",
    )

    # 4H. users (self, active org co-members for display joins, and auth/invite flows)
    _create_policy(
        "users",
        "rls_users_select",
        "SELECT",
        using_expr=(
            "id = app_security.current_user_id() "
            "OR app_security.context_mode() = 'auth' "
            "OR EXISTS ("
            "SELECT 1 FROM public.organization_users ou "
            "WHERE ou.user_id = users.id "
            "AND ou.organization_id = app_security.current_org_id()"
            ")"
        ),
    )
    _create_policy(
        "users",
        "rls_users_insert",
        "INSERT",
        check_expr="app_security.context_mode() = 'auth'",
    )
    _create_policy(
        "users",
        "rls_users_update",
        "UPDATE",
        using_expr="id = app_security.current_user_id() OR app_security.context_mode() = 'auth'",
        check_expr="id = app_security.current_user_id() OR app_security.context_mode() = 'auth'",
    )

    # 4I. refresh_tokens (strictly auth-flow only)
    auth_only = "app_security.context_mode() = 'auth'"
    _create_policy("refresh_tokens", "rls_refresh_tokens_select", "SELECT", using_expr=auth_only)
    _create_policy("refresh_tokens", "rls_refresh_tokens_insert", "INSERT", check_expr=auth_only)
    _create_policy("refresh_tokens", "rls_refresh_tokens_update", "UPDATE", using_expr=auth_only, check_expr=auth_only)


def downgrade() -> None:
    # Drop all policies owned by Stage 2A on the 25 application tables (leaves Stage 1 RLS enabled)
    all_app_tables = SIUD_TABLES + SIU_NO_DELETE_TABLES + APPEND_ONLY_SI_TABLES
    for tbl in all_app_tables:
        for suffix in ("select", "insert", "update", "delete"):
            op.execute(sa.text(f'DROP POLICY IF EXISTS "rls_{tbl}_{suffix}" ON public."{tbl}"'))

    # Revoke billcraft_app privileges and drop helper schema
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'billcraft_app') THEN
                    REVOKE ALL ON ALL TABLES IN SCHEMA public FROM billcraft_app;
                    REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM billcraft_app;
                    REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM billcraft_app;
                    REVOKE ALL ON SCHEMA public FROM billcraft_app;
                    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'app_security') THEN
                        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app_security FROM billcraft_app;
                        REVOKE ALL ON SCHEMA app_security FROM billcraft_app;
                    END IF;
                END IF;
            END
            $$;
            """
        )
    )
    op.execute(sa.text("DROP SCHEMA IF EXISTS app_security CASCADE"))
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'billcraft_app') THEN
                    DROP ROLE billcraft_app;
                END IF;
            END
            $$;
            """
        )
    )
