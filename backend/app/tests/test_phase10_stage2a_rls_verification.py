"""Phase 10 — Step 5B Stage 2A: Restricted Role (billcraft_app) & RLS Verification Suite.

Tests `billcraft_app` DIRECTLY through Supabase Supavisor Session Pooler
(`billcraft_app.<project_ref>`) with an ephemeral in-memory password (never logged or
hardcoded), while verifying that FastAPI remains on the existing `postgres` DATABASE_URL
and all Stage 1 PostgREST protections stay intact.

Opt-in via `RUN_LIVE_SUPABASE_STAGE2A_TESTS=1`.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import os
import secrets
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app as fastapi_app
from app.tests.test_phase10_supabase_storage_live import _cleanup_temporary_orgs_and_users

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_SUPABASE_STAGE2A_TESTS") != "1",
    reason="Live Stage 2A billcraft_app RLS tests run only when RUN_LIVE_SUPABASE_STAGE2A_TESTS=1.",
)

ALL_25_APP_TABLES = [
    "users",
    "refresh_tokens",
    "organizations",
    "organization_users",
    "business_profiles",
    "organization_settings",
    "document_sequences",
    "templates",
    "template_versions",
    "customers",
    "customer_addresses",
    "product_categories",
    "products",
    "invoices",
    "invoice_items",
    "invoice_tax_breakdowns",
    "invoice_payments",
    "quotations",
    "quotation_items",
    "quotation_status_history",
    "quotation_share_links",
    "quotation_responses",
    "document_files",
    "document_shares",
    "audit_logs",
]

SIUD_TABLES = {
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
}

SIU_NO_DELETE_TABLES = {
    "users",
    "refresh_tokens",
    "organizations",
    "business_profiles",
    "organization_settings",
    "document_sequences",
    "invoice_payments",
    "quotation_share_links",
}

APPEND_ONLY_TABLES = {
    "audit_logs",
    "quotation_status_history",
    "quotation_responses",
    "document_shares",
}


def _build_billcraft_app_url(ephemeral_password: str) -> str:
    """Derive Supavisor Session Pooler URL for `billcraft_app.<project_ref>` from settings.DATABASE_URL."""
    parsed = make_url(settings.DATABASE_URL)
    base_user = parsed.username or "postgres"
    if "." in base_user:
        _, project_ref = base_user.split(".", 1)
        app_user = f"billcraft_app.{project_ref}"
    else:
        app_user = "billcraft_app"
    app_url = parsed.set(username=app_user, password=ephemeral_password)
    return app_url.render_as_string(hide_password=False)


def _set_rls_ctx(
    conn,
    *,
    org_id: str | None = None,
    user_id: str | None = None,
    mode: str = "tenant",
    public_token_hash: str | None = None,
) -> None:
    conn.execute(
        text(
            """
            SELECT
                set_config('app.current_org_id', :org_id, true),
                set_config('app.current_user_id', :user_id, true),
                set_config('app.context_mode', :mode, true),
                set_config('app.public_token_hash', :tok_hash, true)
            """
        ),
        {
            "org_id": org_id or "",
            "user_id": user_id or "",
            "mode": mode,
            "tok_hash": public_token_hash or "",
        },
    )


def _seed_tenant_graph(db, label: str, run_tag: str) -> dict[str, str]:
    """Seed one complete temporary organization spanning ALL 25 application tables (via postgres)."""
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()

    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    bp_id = str(uuid.uuid4())
    os_id = str(uuid.uuid4())
    seq_id = str(uuid.uuid4())
    rt_id = str(uuid.uuid4())
    tpl_id = str(uuid.uuid4())
    tpl_ver_id = str(uuid.uuid4())
    cust_id = str(uuid.uuid4())
    addr_id = str(uuid.uuid4())
    cat_id = str(uuid.uuid4())
    prod_id = str(uuid.uuid4())
    inv_id = str(uuid.uuid4())
    inv_item_id = str(uuid.uuid4())
    inv_tax_id = str(uuid.uuid4())
    pay_id = str(uuid.uuid4())
    quo_id = str(uuid.uuid4())
    quo_item_id = str(uuid.uuid4())
    quo_hist_id = str(uuid.uuid4())
    share_link_id = str(uuid.uuid4())
    quo_resp_id = str(uuid.uuid4())
    doc_file_id = str(uuid.uuid4())
    doc_share_id = str(uuid.uuid4())
    audit_id = str(uuid.uuid4())

    raw_share_token = f"stage2a-{label}-{run_tag}-{secrets.token_urlsafe(18)}"
    share_token_hash = hashlib.sha256(raw_share_token.encode("utf-8")).hexdigest()
    refresh_token_hash = hashlib.sha256(f"rt-{label}-{run_tag}".encode("utf-8")).hexdigest()

    db.execute(
        text(
            """
            INSERT INTO public.users (id, email, full_name, password_hash, is_active, created_at, updated_at)
            VALUES (:id, :email, :name, 'not-a-real-login-hash', true, :now, :now)
            """
        ),
        {"id": user_id, "email": f"stage2a-{label}-{run_tag}@example.test", "name": f"Stage2A User {label}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.refresh_tokens (id, user_id, token_hash, expires_at, created_at)
            VALUES (:id, :uid, :th, :exp, :now)
            """
        ),
        {"id": rt_id, "uid": user_id, "th": refresh_token_hash, "exp": now + timedelta(days=7), "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.organizations (id, name, slug, currency, created_at, updated_at)
            VALUES (:id, :name, :slug, 'INR', :now, :now)
            """
        ),
        {"id": org_id, "name": f"Stage2A Org {label} {run_tag}", "slug": f"stage2a-{label}-{run_tag}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.organization_users (id, organization_id, user_id, role, created_at)
            VALUES (:id, :oid, :uid, 'Owner', :now)
            """
        ),
        {"id": member_id, "oid": org_id, "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.business_profiles (id, organization_id, business_name, business_type, state, state_code, updated_at)
            VALUES (:id, :oid, :bname, 'Proprietorship', 'Gujarat', '24', :now)
            """
        ),
        {"id": bp_id, "oid": org_id, "bname": f"Stage2A Biz {label}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.organization_settings (id, organization_id, updated_at)
            VALUES (:id, :oid, :now)
            """
        ),
        {"id": os_id, "oid": org_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.document_sequences (id, organization_id, doc_kind, prefix, fiscal_year, last_number)
            VALUES (:id, :oid, 'invoice', 'INV', '2026', 1)
            """
        ),
        {"id": seq_id, "oid": org_id},
    )
    db.execute(
        text(
            """
            INSERT INTO public.templates (id, organization_id, name, document_type, paper_size, current_version, is_archived, created_by, created_at, updated_at)
            VALUES (:id, :oid, :name, 'gst_invoice', 'A4', 1, false, :uid, :now, :now)
            """
        ),
        {"id": tpl_id, "oid": org_id, "name": f"Template {label}", "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.template_versions (id, template_id, version_number, paper_config_json, form_fields_json, document_elements_json, bindings_json, styling_json, created_by, created_at)
            VALUES (:id, :tid, 1, '{}'::jsonb, '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, '{}'::jsonb, :uid, :now)
            """
        ),
        {"id": tpl_ver_id, "tid": tpl_id, "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.customers (id, organization_id, customer_name, customer_type, gst_registration_type, phone, state, state_code, is_archived, created_at, updated_at)
            VALUES (:id, :oid, :name, 'Business', 'Unregistered', '9999900099', 'Gujarat', '24', false, :now, :now)
            """
        ),
        {"id": cust_id, "oid": org_id, "name": f"Customer {label}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.customer_addresses (id, customer_id, address_type, line1, is_default)
            VALUES (:id, :cid, 'billing', :line1, true)
            """
        ),
        {"id": addr_id, "cid": cust_id, "line1": f"100 Main St {label}"},
    )
    db.execute(
        text(
            """
            INSERT INTO public.product_categories (id, organization_id, name, created_at)
            VALUES (:id, :oid, :name, :now)
            """
        ),
        {"id": cat_id, "oid": org_id, "name": f"Category {label}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.products (id, organization_id, category_id, item_type, product_name, product_code, unit, price, gst_rate, tax_inclusive, is_archived, created_at, updated_at)
            VALUES (:id, :oid, :catid, 'product', :pname, :pcode, 'Nos', 500.00, 18.00, false, false, :now, :now)
            """
        ),
        {"id": prod_id, "oid": org_id, "catid": cat_id, "pname": f"Product {label}", "pcode": f"SKU-{label}-{run_tag}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.invoices (
                id, organization_id, customer_id, template_id, template_version_id,
                invoice_number, status, is_gst, issue_date, place_of_supply,
                subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total, tax_total,
                round_off, grand_total, amount_paid, custom_fields_json, snapshot_json, created_by, created_at, updated_at
            ) VALUES (
                :id, :oid, :cid, :tid, :tvid,
                :num, 'Issued', true, :today, 'Gujarat',
                1000.00, 0.00, 1000.00, 90.00, 90.00, 0.00, 180.00,
                0.00, 1180.00, 0.00, '{}'::jsonb, '{}'::jsonb, :uid, :now, :now
            )
            """
        ),
        {
            "id": inv_id,
            "oid": org_id,
            "cid": cust_id,
            "tid": tpl_id,
            "tvid": tpl_ver_id,
            "num": f"INV-{label}-{run_tag}",
            "today": today,
            "uid": user_id,
            "now": now,
        },
    )
    db.execute(
        text(
            """
            INSERT INTO public.invoice_items (
                id, invoice_id, product_id, name, quantity, unit_price, discount_percent, discount_amount,
                taxable_value, gst_rate, cgst_amount, sgst_amount, igst_amount, total_tax, line_total, tax_inclusive
            ) VALUES (
                :id, :iid, :pid, :name, 1, 1000.00, 0, 0,
                1000.00, 18.00, 90.00, 90.00, 0, 180.00, 1180.00, false
            )
            """
        ),
        {"id": inv_item_id, "iid": inv_id, "pid": prod_id, "name": f"Inv Item {label}"},
    )
    db.execute(
        text(
            """
            INSERT INTO public.invoice_tax_breakdowns (
                id, invoice_id, hsn_sac, gst_rate, taxable_value, cgst_amount, sgst_amount, igst_amount, total_tax
            ) VALUES (
                :id, :iid, '998314', 18.00, 1000.00, 90.00, 90.00, 0, 180.00
            )
            """
        ),
        {"id": inv_tax_id, "iid": inv_id},
    )
    db.execute(
        text(
            """
            INSERT INTO public.invoice_payments (
                id, organization_id, invoice_id, payment_date, amount, payment_method, status, recorded_by, created_at, updated_at
            ) VALUES (
                :id, :oid, :iid, :today, 500.00, 'Bank Transfer', 'Posted', :uid, :now, :now
            )
            """
        ),
        {"id": pay_id, "oid": org_id, "iid": inv_id, "today": today, "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.quotations (
                id, organization_id, customer_id, template_id, template_version_id,
                quotation_number, status, is_gst, issue_date, place_of_supply,
                subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total, tax_total,
                round_off, grand_total, custom_fields_json, snapshot_json, follow_up_count, created_by, created_at, updated_at
            ) VALUES (
                :id, :oid, :cid, :tid, :tvid,
                :num, 'Sent', true, :today, 'Gujarat',
                1000.00, 0.00, 1000.00, 90.00, 90.00, 0.00, 180.00,
                0.00, 1180.00, '{}'::jsonb, '{}'::jsonb, 0, :uid, :now, :now
            )
            """
        ),
        {
            "id": quo_id,
            "oid": org_id,
            "cid": cust_id,
            "tid": tpl_id,
            "tvid": tpl_ver_id,
            "num": f"QUO-{label}-{run_tag}",
            "today": today,
            "uid": user_id,
            "now": now,
        },
    )
    db.execute(
        text(
            """
            INSERT INTO public.quotation_items (
                id, quotation_id, product_id, name, quantity, unit_price, discount_percent, discount_amount,
                taxable_value, gst_rate, cgst_amount, sgst_amount, igst_amount, total_tax, line_total, tax_inclusive
            ) VALUES (
                :id, :qid, :pid, :name, 1, 1000.00, 0, 0,
                1000.00, 18.00, 90.00, 90.00, 0, 180.00, 1180.00, false
            )
            """
        ),
        {"id": quo_item_id, "qid": quo_id, "pid": prod_id, "name": f"Quo Item {label}"},
    )
    db.execute(
        text(
            """
            INSERT INTO public.quotation_status_history (
                id, organization_id, quotation_id, event_type, from_status, to_status,
                changed_by_type, changed_by_user_id, metadata_json, created_at
            ) VALUES (
                :id, :oid, :qid, 'status_changed', 'Draft', 'Sent',
                'user', :uid, '{}'::jsonb, :now
            )
            """
        ),
        {"id": quo_hist_id, "oid": org_id, "qid": quo_id, "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.quotation_share_links (
                id, organization_id, quotation_id, token_hash, token_preview,
                expires_at, allow_pdf_download, access_count, created_by, created_at
            ) VALUES (
                :id, :oid, :qid, :th, 'stage2...test',
                :exp, true, 0, :uid, :now
            )
            """
        ),
        {"id": share_link_id, "oid": org_id, "qid": quo_id, "th": share_token_hash, "exp": now + timedelta(days=7), "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.quotation_responses (
                id, organization_id, quotation_id, share_link_id, response_type,
                responder_name, request_metadata_json, responded_at
            ) VALUES (
                :id, :oid, :qid, :slid, 'Accepted',
                :rname, '{}'::jsonb, :now
            )
            """
        ),
        {"id": quo_resp_id, "oid": org_id, "qid": quo_id, "slid": share_link_id, "rname": f"Buyer {label}", "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.document_files (
                id, organization_id, document_kind, document_id, document_number,
                storage_driver, storage_key, file_name, mime_type, size_bytes, created_by, created_at
            ) VALUES (
                :id, :oid, 'invoice', :iid, :num,
                'supabase', :skey, 'test.pdf', 'application/pdf', 123, :uid, :now
            )
            """
        ),
        {
            "id": doc_file_id,
            "oid": org_id,
            "iid": inv_id,
            "num": f"INV-{label}-{run_tag}",
            "skey": f"documents/{org_id}/invoices/test-{label}.pdf",
            "uid": user_id,
            "now": now,
        },
    )
    db.execute(
        text(
            """
            INSERT INTO public.document_shares (
                id, organization_id, document_kind, document_id, channel, shared_by, created_at
            ) VALUES (
                :id, :oid, 'invoice', :iid, 'whatsapp', :uid, :now
            )
            """
        ),
        {"id": doc_share_id, "oid": org_id, "iid": inv_id, "uid": user_id, "now": now},
    )
    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (
                id, organization_id, user_id, action, entity_type, entity_id, metadata_json, created_at
            ) VALUES (
                :id, :oid, :uid, 'stage2a.seeded', 'organization', :eid, '{}'::jsonb, :now
            )
            """
        ),
        {"id": audit_id, "oid": org_id, "eid": org_id, "uid": user_id, "now": now},
    )

    return {
        "users": user_id,
        "refresh_tokens": rt_id,
        "organizations": org_id,
        "organization_users": member_id,
        "business_profiles": bp_id,
        "organization_settings": os_id,
        "document_sequences": seq_id,
        "templates": tpl_id,
        "template_versions": tpl_ver_id,
        "customers": cust_id,
        "customer_addresses": addr_id,
        "product_categories": cat_id,
        "products": prod_id,
        "invoices": inv_id,
        "invoice_items": inv_item_id,
        "invoice_tax_breakdowns": inv_tax_id,
        "invoice_payments": pay_id,
        "quotations": quo_id,
        "quotation_items": quo_item_id,
        "quotation_status_history": quo_hist_id,
        "quotation_share_links": share_link_id,
        "quotation_responses": quo_resp_id,
        "document_files": doc_file_id,
        "document_shares": doc_share_id,
        "audit_logs": audit_id,
        "_share_token_hash": share_token_hash,
        "_refresh_token_hash": refresh_token_hash,
        "_email": f"stage2a-{label}-{run_tag}@example.test",
    }


def test_stage2a_role_attributes_privileges_and_stage1_preservation():
    assert settings.ENVIRONMENT != "production"

    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))

        # 1. Revision & current FastAPI runtime role stays `postgres`
        assert db.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one() == "0007_phase10_billcraft_app_rls"
        assert db.execute(text("SELECT current_user")).scalar_one() == "postgres"

        # 2. Verify billcraft_app role attributes
        role_row = db.execute(
            text(
                """
                SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls
                FROM pg_roles
                WHERE rolname = 'billcraft_app'
                """
            )
        ).fetchone()
        assert role_row is not None
        rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls = role_row
        assert rolsuper is False
        assert rolinherit is False
        assert rolcreaterole is False
        assert rolcreatedb is False
        assert rolcanlogin is True
        assert rolbypassrls is False

        # 3. Verify zero table ownership and zero role memberships for billcraft_app
        owned = db.execute(
            text(
                """
                SELECT COUNT(*) FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND pg_get_userbyid(c.relowner) = 'billcraft_app'
                """
            )
        ).scalar_one()
        assert owned == 0

        memberships = db.execute(
            text(
                """
                SELECT r.rolname
                FROM pg_auth_members am
                JOIN pg_roles r ON r.oid = am.roleid
                JOIN pg_roles m ON m.oid = am.member
                WHERE m.rolname = 'billcraft_app'
                """
            )
        ).fetchall()
        assert memberships == [], f"Unexpected role memberships for billcraft_app: {memberships}"

        # 4. Verify exact privilege matrix across all 26 tables
        for tbl in ALL_25_APP_TABLES + ["alembic_version"]:
            privs = {
                p
                for p in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
                if db.execute(
                    text("SELECT has_table_privilege('billcraft_app', :t, :p)"),
                    {"t": f"public.{tbl}", "p": p},
                ).scalar_one()
            }
            if tbl == "alembic_version":
                assert privs == set(), f"alembic_version should have ZERO grants for billcraft_app: {privs}"
            elif tbl in SIUD_TABLES:
                assert privs == {"SELECT", "INSERT", "UPDATE", "DELETE"}, f"{tbl} unexpected privs: {privs}"
            elif tbl in SIU_NO_DELETE_TABLES:
                assert privs == {"SELECT", "INSERT", "UPDATE"}, f"{tbl} unexpected privs: {privs}"
            elif tbl in APPEND_ONLY_TABLES:
                assert privs == {"SELECT", "INSERT"}, f"{tbl} unexpected privs: {privs}"

        # 5. Verify Stage 1 protections remain intact: zero policies for anon/authenticated,
        #    all 26 tables RLS=ON, zero anon/authenticated/service_role table privileges.
        rls_off = db.execute(
            text(
                """
                SELECT COUNT(*) FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relrowsecurity
                """
            )
        ).scalar_one()
        assert rls_off == 0

        non_app_policies = db.execute(
            text(
                """
                SELECT tablename, policyname, roles
                FROM pg_policies
                WHERE schemaname = 'public' AND roles <> ARRAY['billcraft_app']::name[]
                """
            )
        ).fetchall()
        assert non_app_policies == [], f"Unexpected non-billcraft_app policies: {non_app_policies}"

        for role in ("anon", "authenticated", "service_role", "public"):
            for tbl in ("users", "invoices", "audit_logs", "alembic_version"):
                assert (
                    db.execute(
                        text("SELECT has_table_privilege(:r, :t, 'SELECT')"),
                        {"r": role, "t": f"public.{tbl}"},
                    ).scalar_one()
                    is False
                )

        # 6. Verify every one of the 25 app tables has at least 2 RLS policies and alembic_version has 0
        pol_counts = dict(
            db.execute(
                text(
                    """
                    SELECT c.relname,
                           (SELECT COUNT(*) FROM pg_policies p WHERE p.schemaname = 'public' AND p.tablename = c.relname)
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                    """
                )
            ).fetchall()
        )
        assert pol_counts["alembic_version"] == 0
        for tbl in ALL_25_APP_TABLES:
            assert pol_counts[tbl] >= 2, f"Expected RLS policies on {tbl}, found {pol_counts[tbl]}"


def test_stage2a_direct_supavisor_login_and_rls_enforcement():
    assert settings.ENVIRONMENT != "production"

    # 1. Assign a strong ephemeral password in memory (never logged, never hardcoded)
    ephemeral_pw = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        # Parameterized quote_literal via format() in DO block? Even simpler: psycopg3 literal escaping via set_config + format('%L')
        db.execute(text("SELECT set_config('app.tmp_pw', :pw, true)"), {"pw": ephemeral_pw})
        db.execute(
            text(
                """
                DO $$
                BEGIN
                    EXECUTE format('ALTER ROLE billcraft_app WITH PASSWORD %L', current_setting('app.tmp_pw', true));
                END
                $$;
                """
            )
        )
        db.commit()

    app_url = _build_billcraft_app_url(ephemeral_pw)
    app_engine = create_engine(
        app_url,
        poolclass=NullPool,
        connect_args={"sslmode": "require"},
        future=True,
    )

    run_tag = uuid.uuid4().hex[:8]
    created_org_ids: list[str] = []
    created_user_ids: list[str] = []

    try:
        # 2. Verify direct Supavisor Session Pooler login as billcraft_app.<project_ref> over TLS
        with app_engine.connect() as conn:
            identity = conn.execute(text("SELECT current_user, session_user")).fetchone()
            assert identity == ("billcraft_app", "billcraft_app")
            raw_pgconn = conn.connection.driver_connection
            assert raw_pgconn.info.transaction_status is not None
            # Verify TLS active on driver connection
            assert getattr(raw_pgconn.pgconn, "ssl_in_use", True) is True

        # 3. Seed Org A and Org B covering ALL 25 application tables (using postgres admin session)
        with SessionLocal() as db:
            ids_a = _seed_tenant_graph(db, "orga", run_tag)
            ids_b = _seed_tenant_graph(db, "orgb", run_tag)
            created_org_ids.extend([ids_a["organizations"], ids_b["organizations"]])
            created_user_ids.extend([ids_a["users"], ids_b["users"]])
            db.commit()

        # 4. Verify NO organization context -> ZERO rows across ALL 25 application tables
        with app_engine.connect() as conn:
            for tbl in ALL_25_APP_TABLES:
                cnt = conn.execute(text(f'SELECT COUNT(*) FROM public."{tbl}"')).scalar_one()
                assert cnt == 0, f"Expected 0 rows on public.{tbl} with no context, got {cnt}"

            # Inserting without org context is rejected by RLS
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text(
                        """
                        INSERT INTO public.customers (id, organization_id, customer_name, phone, state, state_code, created_at, updated_at)
                        VALUES (:id, :oid, 'NoCtx', '9999900000', 'Gujarat', '24', now(), now())
                        """
                    ),
                    {"id": str(uuid.uuid4()), "oid": ids_a["organizations"]},
                )
            conn.rollback()

        # 5. Verify Org A sees ONLY Org A across all 24 tenant tables (and 0 on refresh_tokens)
        with app_engine.connect() as conn:
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            for tbl in ALL_25_APP_TABLES:
                found_ids = {str(r[0]) for r in conn.execute(text(f'SELECT id FROM public."{tbl}"')).fetchall()}
                if tbl == "refresh_tokens":
                    assert found_ids == set(), "refresh_tokens must not be visible in tenant mode"
                else:
                    assert ids_a[tbl] in found_ids, f"Org A missing its own row in public.{tbl}"
                    assert ids_b[tbl] not in found_ids, f"Org A leaked Org B row in public.{tbl}!"
            conn.rollback()

        # 6. Verify Org B sees ONLY Org B across all 24 tenant tables (and 0 on refresh_tokens)
        with app_engine.connect() as conn:
            _set_rls_ctx(conn, org_id=ids_b["organizations"], user_id=ids_b["users"], mode="tenant")
            for tbl in ALL_25_APP_TABLES:
                found_ids = {str(r[0]) for r in conn.execute(text(f'SELECT id FROM public."{tbl}"')).fetchall()}
                if tbl == "refresh_tokens":
                    assert found_ids == set()
                else:
                    assert ids_b[tbl] in found_ids, f"Org B missing its own row in public.{tbl}"
                    assert ids_a[tbl] not in found_ids, f"Org B leaked Org A row in public.{tbl}!"
            conn.rollback()

        # 7. Cross-org INSERT / UPDATE / child-table spoofing rejected under Org A context
        with app_engine.connect() as conn:
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")

            # Wrong org INSERT on direct table
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text(
                        """
                        INSERT INTO public.customers (id, organization_id, customer_name, phone, state, state_code, created_at, updated_at)
                        VALUES (:id, :oid, 'CrossOrg', '9999900001', 'Gujarat', '24', now(), now())
                        """
                    ),
                    {"id": str(uuid.uuid4()), "oid": ids_b["organizations"]},
                )
            conn.rollback()

            # Wrong org UPDATE (reassigning Org A customer to Org B -> WITH CHECK failure)
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text("UPDATE public.customers SET organization_id = :org_b WHERE id = :cid"),
                    {"org_b": ids_b["organizations"], "cid": ids_a["customers"]},
                )
            conn.rollback()

            # Updating/deleting Org B row by UUID affects 0 rows
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            upd = conn.execute(
                text("UPDATE public.customers SET customer_name = 'Tampered' WHERE id = :cid"),
                {"cid": ids_b["customers"]},
            )
            assert upd.rowcount == 0
            dele = conn.execute(
                text("DELETE FROM public.customers WHERE id = :cid"),
                {"cid": ids_b["customers"]},
            )
            assert dele.rowcount == 0

            # Child table INSERT targeting Org B parent (customer_addresses, invoice_items, template_versions)
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text(
                        """
                        INSERT INTO public.customer_addresses (id, customer_id, address_type, line1, is_default)
                        VALUES (:id, :cid_b, 'shipping', 'Spoofed', false)
                        """
                    ),
                    {"id": str(uuid.uuid4()), "cid_b": ids_b["customers"]},
                )
            conn.rollback()

            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text(
                        """
                        INSERT INTO public.template_versions (
                            id, template_id, version_number, paper_config_json, form_fields_json,
                            document_elements_json, bindings_json, styling_json, created_at
                        ) VALUES (:id, :tid_b, 99, '{}'::jsonb, '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, '{}'::jsonb, now())
                        """
                    ),
                    {"id": str(uuid.uuid4()), "tid_b": ids_b["templates"]},
                )
            conn.rollback()

        # 8. Append-only enforcement (audit_logs, quotation_status_history, quotation_responses, document_shares)
        #    and payment reversal allowed / payment DELETE denied
        with app_engine.connect() as conn:
            # Verify valid INSERT on audit_logs succeeds for Org A
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            conn.execute(
                text(
                    """
                    INSERT INTO public.audit_logs (id, organization_id, user_id, action, entity_type, entity_id, metadata_json, created_at)
                    VALUES (:id, :oid, :uid, 'stage2a.rls_ok', 'organization', :eid, '{}'::jsonb, now())
                    """
                ),
                {"id": str(uuid.uuid4()), "oid": ids_a["organizations"], "eid": ids_a["organizations"], "uid": ids_a["users"]},
            )
            # Verify valid payment reversal UPDATE succeeds for Org A
            rev_upd = conn.execute(
                text(
                    """
                    UPDATE public.invoice_payments
                    SET status = 'Reversed', reversal_reason = 'Stage2A test', reversed_at = now()
                    WHERE id = :pid
                    """
                ),
                {"pid": ids_a["invoice_payments"]},
            )
            assert rev_upd.rowcount == 1
            conn.rollback()

            # Append-only UPDATE & DELETE must fail with permission denied
            for tbl, col, val in (
                ("audit_logs", "action", "tampered"),
                ("quotation_status_history", "reason", "tampered"),
                ("quotation_responses", "comment", "tampered"),
                ("document_shares", "channel", "tampered"),
            ):
                _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
                with pytest.raises(ProgrammingError) as u_exc:
                    conn.execute(text(f'UPDATE public."{tbl}" SET "{col}" = :v WHERE id = :id'), {"v": val, "id": ids_a[tbl]})
                assert "permission denied" in str(u_exc.value).lower()
                conn.rollback()

                _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
                with pytest.raises(ProgrammingError) as d_exc:
                    conn.execute(text(f'DELETE FROM public."{tbl}" WHERE id = :id'), {"id": ids_a[tbl]})
                assert "permission denied" in str(d_exc.value).lower()
                conn.rollback()

            # Payment DELETE must fail with permission denied
            _set_rls_ctx(conn, org_id=ids_a["organizations"], user_id=ids_a["users"], mode="tenant")
            with pytest.raises(ProgrammingError) as p_exc:
                conn.execute(text("DELETE FROM public.invoice_payments WHERE id = :id"), {"id": ids_a["invoice_payments"]})
            assert "permission denied" in str(p_exc.value).lower()
            conn.rollback()

        # 9. Public quotation token lookup isolation (no org_id set yet -> sees ONLY matching link)
        with app_engine.connect() as conn:
            _set_rls_ctx(conn, mode="public_quotation", public_token_hash=ids_a["_share_token_hash"])
            links = conn.execute(text("SELECT id, organization_id FROM public.quotation_share_links")).fetchall()
            assert len(links) == 1
            assert str(links[0][0]) == ids_a["quotation_share_links"]
            assert str(links[0][1]) == ids_a["organizations"]
            # Access count increment succeeds on matching link
            inc = conn.execute(
                text("UPDATE public.quotation_share_links SET access_count = access_count + 1 WHERE id = :id"),
                {"id": ids_a["quotation_share_links"]},
            )
            assert inc.rowcount == 1
            # Before binding org_id, quotations table still returns 0 rows
            assert conn.execute(text("SELECT COUNT(*) FROM public.quotations")).scalar_one() == 0
            # After binding resolved org_id, ONLY Org A's quotation is visible
            _set_rls_ctx(
                conn,
                org_id=ids_a["organizations"],
                mode="public_quotation",
                public_token_hash=ids_a["_share_token_hash"],
            )
            q_ids = {str(r[0]) for r in conn.execute(text("SELECT id FROM public.quotations")).fetchall()}
            assert q_ids == {ids_a["quotations"]}
            conn.rollback()

        # 10. Auth mode (`refresh_tokens` and `users` lookup)
        with app_engine.connect() as conn:
            _set_rls_ctx(conn, mode="auth")
            u_row = conn.execute(text("SELECT id FROM public.users WHERE email = :em"), {"em": ids_a["_email"]}).fetchone()
            assert u_row is not None and str(u_row[0]) == ids_a["users"]
            rt_row = conn.execute(
                text("SELECT id FROM public.refresh_tokens WHERE token_hash = :th"),
                {"th": ids_a["_refresh_token_hash"]},
            ).fetchone()
            assert rt_row is not None and str(rt_row[0]) == ids_a["refresh_tokens"]
            conn.rollback()

        # 11. Forbidden system/DDL/escalation operations: alembic_version, CREATE TABLE, ALTER ROLE BYPASSRLS, TRUNCATE
        with app_engine.connect() as conn:
            with pytest.raises(ProgrammingError) as exc1:
                conn.execute(text("SELECT version_num FROM public.alembic_version"))
            assert "permission denied" in str(exc1.value).lower()
            conn.rollback()

            with pytest.raises(ProgrammingError) as exc2:
                conn.execute(text("CREATE TABLE public.stage2a_should_fail (id int)"))
            assert "permission denied" in str(exc2.value).lower()
            conn.rollback()

            with pytest.raises(ProgrammingError) as exc3:
                conn.execute(text("ALTER ROLE billcraft_app BYPASSRLS"))
            assert "permission denied" in str(exc3.value).lower() or "superuser" in str(exc3.value).lower()
            conn.rollback()

            with pytest.raises(ProgrammingError) as exc4:
                conn.execute(text("TRUNCATE public.customers"))
            assert "permission denied" in str(exc4.value).lower()
            conn.rollback()

        # 12. Confirm FastAPI health endpoints remain 200 OK via unchanged postgres DATABASE_URL
        with TestClient(fastapi_app) as tc:
            for path in ("/api/v1/health", "/api/v1/health/db", "/api/v1/health/storage", "/api/v1/health/ready"):
                r = tc.get(path)
                assert r.status_code == 200, f"{path} failed: {r.status_code} {r.text}"
    finally:
        app_engine.dispose()
        _cleanup_temporary_orgs_and_users(created_org_ids, created_user_ids)
