"""Phase 10 — Step 5B Stage 1: PostgREST Database Lockdown Verification Suite.

Verifies against the live non-production BillCraft Supabase testing project:
1. Alembic revision is at `0006_phase10_postgrest_lockdown`.
2. RLS is enabled on all 26 `public` tables (25 BillCraft app tables + `alembic_version`)
   with zero permissive policies for `anon` or `authenticated`.
3. `ix_customer_addresses_customer_id` index exists.
4. `PUBLIC`, `anon`, `authenticated`, and `service_role` hold ZERO table privileges on
   all 26 `public` tables, and live `SET LOCAL ROLE` queries fail with `InsufficientPrivilege`.
5. Direct PostgREST (`/rest/v1/*`) access using `SUPABASE_SERVICE_ROLE_KEY` cannot read
   BillCraft `public` tables.
6. `pg_default_acl` for `postgres` in `public` no longer grants table/sequence/function
   privileges to `anon`, `authenticated`, or `service_role`.
7. `storage` schema permissions remain completely intact and untouched, and `billcraft_app`
   was NOT created.
8. FastAPI health endpoints (`/health`, `/health/db`, `/health/storage`, `/health/ready`)
   return HTTP 200, and end-to-end invoice, payment + reversal, quotation, share-link,
   public quotation response, and quotation-to-invoice conversion workflows remain 100%
   functional with guaranteed cleanup of ONLY temporary test records.

Opt-in via `RUN_LIVE_SUPABASE_LOCKDOWN_TESTS=1`.
"""

from datetime import datetime, timezone
import os
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app as fastapi_app
from app.tests.test_phase10_supabase_storage_live import _cleanup_temporary_orgs_and_users

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_SUPABASE_LOCKDOWN_TESTS") != "1",
    reason="Live Stage 1 lockdown verification runs only when RUN_LIVE_SUPABASE_LOCKDOWN_TESTS=1.",
)

EXPECTED_26_TABLES = sorted(
    [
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
    ]
)

ALL_TABLE_PRIVS = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def test_stage1_catalog_rls_privileges_and_storage_integrity():
    assert settings.ENVIRONMENT != "production", "Refusing to run live test in production."

    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))

        # 1. Confirm Alembic head & current connection stays on postgres (no Layer 2 billcraft_app yet)
        rev = db.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
        assert rev == "0006_phase10_postgrest_lockdown"

        cur_user = db.execute(text("SELECT current_user")).scalar_one()
        assert cur_user == "postgres"

        has_billcraft_app = db.execute(
            text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname = 'billcraft_app')")
        ).scalar_one()
        assert has_billcraft_app is False, "Layer 2 role billcraft_app must not exist in Stage 1"

        # 2. Confirm all 26 tables have RLS enabled and zero policies
        rows = db.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity,
                       (SELECT COUNT(*) FROM pg_policies p WHERE p.schemaname = 'public' AND p.tablename = c.relname)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                ORDER BY c.relname
                """
            )
        ).fetchall()
        found_tables = [r[0] for r in rows]
        assert found_tables == EXPECTED_26_TABLES
        for tname, rls_on, pol_count in rows:
            assert rls_on is True, f"RLS not enabled on public.{tname}"
            assert pol_count == 0, f"Unexpected RLS policy on public.{tname} in Stage 1"

        # 3. Confirm missing index ix_customer_addresses_customer_id now exists
        idx_exists = db.execute(
            text(
                """
                SELECT EXISTS(
                    SELECT 1 FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND tablename = 'customer_addresses'
                      AND indexname = 'ix_customer_addresses_customer_id'
                )
                """
            )
        ).scalar_one()
        assert idx_exists is True

        # 4. Confirm zero table privileges for PUBLIC, anon, authenticated, service_role on all 26 tables
        for tname in EXPECTED_26_TABLES:
            for role in ("public", "anon", "authenticated", "service_role"):
                for priv in ALL_TABLE_PRIVS:
                    has_priv = db.execute(
                        text("SELECT has_table_privilege(:r, :t, :p)"),
                        {"r": role, "t": f"public.{tname}", "p": priv},
                    ).scalar_one()
                    assert has_priv is False, f"Role {role} unexpectedly retains {priv} on public.{tname}"

            # Confirm postgres retains full table access
            assert db.execute(
                text("SELECT has_table_privilege('postgres', :t, 'SELECT')"),
                {"t": f"public.{tname}"},
            ).scalar_one() is True

        # 5. Confirm explicit anon/authenticated schema grants were removed from public.nspacl
        public_acl = db.execute(
            text("SELECT nspacl::text FROM pg_namespace WHERE nspname = 'public'")
        ).scalar_one()
        assert "anon=" not in public_acl
        assert "authenticated=" not in public_acl

        # 6. Confirm pg_default_acl for postgres in public no longer grants to anon/authenticated/service_role
        default_acls = db.execute(
            text(
                """
                SELECT d.defaclobjtype, d.defaclacl::text
                FROM pg_default_acl d
                JOIN pg_namespace n ON n.oid = d.defaclnamespace
                WHERE n.nspname = 'public'
                  AND pg_get_userbyid(d.defaclrole) = 'postgres'
                """
            )
        ).fetchall()
        for obj_type, acl_text in default_acls:
            for forbidden in ("anon=", "authenticated=", "service_role="):
                assert forbidden not in (acl_text or ""), (
                    f"Default ACL for postgres ({obj_type}) still contains {forbidden}: {acl_text}"
                )

        # 7. Confirm storage schema & storage.buckets / storage.objects permissions are untouched
        storage_acl = db.execute(
            text("SELECT nspacl::text FROM pg_namespace WHERE nspname = 'storage'")
        ).scalar_one()
        assert "supabase_storage_admin=" in storage_acl
        assert "service_role=" in storage_acl
        for tbl in ("buckets", "objects"):
            assert db.execute(
                text("SELECT has_table_privilege('service_role', :t, 'SELECT')"),
                {"t": f"storage.{tbl}"},
            ).scalar_one() is True


def test_stage1_live_role_impersonation_and_postgrest_denial():
    # 1. Verify SET LOCAL ROLE anon / authenticated / service_role is rejected on BillCraft tables
    for role in ("anon", "authenticated", "service_role"):
        for target_table in ("users", "invoices", "invoice_payments", "audit_logs", "alembic_version"):
            with SessionLocal() as db:
                db.execute(text("SET TRANSACTION READ ONLY"))
                db.execute(text(f"SET LOCAL ROLE {role}"))
                with pytest.raises(ProgrammingError) as exc_info:
                    db.execute(text(f'SELECT COUNT(*) FROM public."{target_table}"'))
                assert "permission denied" in str(exc_info.value).lower()
                db.rollback()

    # 2. Verify live PostgREST REST API cannot read BillCraft tables even with service_role key
    if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY:
        headers = {
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        }
        with httpx.Client(timeout=15.0) as client:
            for table_name in ("users", "invoices", "audit_logs", "alembic_version"):
                resp = client.get(
                    f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/{table_name}?select=*&limit=1",
                    headers=headers,
                )
                assert resp.status_code in (401, 403, 404), (
                    f"PostgREST unexpectedly allowed access to {table_name}: HTTP {resp.status_code}"
                )


def test_stage1_fastapi_health_and_core_workflows_preserved():
    run_tag = uuid.uuid4().hex[:10]
    created_org_ids: list[str] = []
    created_user_ids: list[str] = []

    try:
        with TestClient(fastapi_app) as tc:
            # 1. Health endpoints all return HTTP 200
            for path in ("/api/v1/health", "/api/v1/health/db", "/api/v1/health/storage", "/api/v1/health/ready"):
                r = tc.get(path)
                assert r.status_code == 200, f"{path} failed: {r.status_code} {r.text}"
            assert tc.get("/api/v1/health/storage").json() == {
                "status": "ok",
                "driver": "supabase",
                "detail": "ok",
            }

            # 2. Register temporary test org & user
            reg = tc.post(
                "/api/v1/auth/register",
                headers={"X-Forwarded-For": "198.51.100.71"},
                json={
                    "email": f"stage1-lockdown-{run_tag}@example.test",
                    "password": "TempTestPassword#2026",
                    "fullName": "Stage1 Lockdown Owner",
                    "organizationName": f"Stage1 Lockdown Org {run_tag}",
                },
            )
            assert reg.status_code == 201, reg.text
            token = reg.json()["accessToken"]
            org_id = reg.json()["organizations"][0]["id"]
            created_org_ids.append(org_id)
            created_user_ids.append(reg.json()["user"]["id"])

            hdrs = {
                "Authorization": f"Bearer {token}",
                "X-Organization-Id": org_id,
                "X-Forwarded-For": "198.51.100.72",
            }

            # 3. Template + Customer + Product
            tpls = tc.get("/api/v1/templates", headers=hdrs)
            assert tpls.status_code == 200, tpls.text
            tpl_payload = tpls.json()
            tpl_list = tpl_payload.get("items", tpl_payload) if isinstance(tpl_payload, dict) else tpl_payload
            template_id = tpl_list[0]["id"]

            cust = tc.post(
                "/api/v1/customers",
                headers=hdrs,
                json={
                    "customerName": f"Stage1 Customer {run_tag}",
                    "email": f"cust-{run_tag}@example.test",
                    "phone": "9999900011",
                    "state": "Gujarat",
                    "stateCode": "24",
                    "billingAddress": "101 MG Road, Ahmedabad",
                },
            )
            assert cust.status_code == 201, cust.text
            customer_id = cust.json()["id"]

            today_iso = datetime.now(timezone.utc).date().isoformat()

            # 4. Invoice workflow: create -> issue -> record payment -> reverse payment
            inv = tc.post(
                "/api/v1/invoices",
                headers=hdrs,
                json={
                    "templateId": template_id,
                    "customerId": customer_id,
                    "issueDate": today_iso,
                    "dueDate": today_iso,
                    "placeOfSupply": "Gujarat",
                    "isGst": True,
                    "issueImmediately": True,
                    "items": [
                        {
                            "name": "Stage 1 Billing Service",
                            "hsnSac": "998314",
                            "quantity": 1,
                            "unit": "Nos",
                            "unitPrice": 1000,
                            "gstRate": 18,
                            "discountPercent": 0,
                        }
                    ],
                },
            )
            assert inv.status_code == 201, inv.text
            inv_id = inv.json()["id"]

            pay = tc.post(
                f"/api/v1/invoices/{inv_id}/payments",
                headers=hdrs,
                json={
                    "amount": 500,
                    "paymentDate": today_iso,
                    "paymentMethod": "Bank Transfer",
                    "referenceNumber": f"UTR-{run_tag}",
                },
            )
            assert pay.status_code in (200, 201), pay.text
            pay_id = pay.json()["payment"]["id"]

            rev_pay = tc.post(
                f"/api/v1/invoices/{inv_id}/payments/{pay_id}/reverse",
                headers=hdrs,
                json={"reason": "Stage 1 verification reversal"},
            )
            assert rev_pay.status_code == 200, rev_pay.text

            # 5. Quotation workflow: create -> issue -> share link -> public view & accept -> convert to invoice
            quo = tc.post(
                "/api/v1/quotations",
                headers=hdrs,
                json={
                    "templateId": template_id,
                    "customerId": customer_id,
                    "issueDate": today_iso,
                    "validUntil": today_iso,
                    "placeOfSupply": "Gujarat",
                    "isGst": True,
                    "items": [
                        {
                            "name": "Stage 1 Consulting",
                            "hsnSac": "998314",
                            "quantity": 2,
                            "unit": "Nos",
                            "unitPrice": 500,
                            "gstRate": 18,
                            "discountPercent": 0,
                        }
                    ],
                },
            )
            assert quo.status_code == 201, quo.text
            quo_id = quo.json()["id"]

            issue_q = tc.post(f"/api/v1/quotations/{quo_id}/issue", headers=hdrs, json={})
            assert issue_q.status_code == 200, issue_q.text

            share = tc.post(
                f"/api/v1/quotations/{quo_id}/share-links",
                headers=hdrs,
                json={"expiresInDays": 7, "allowPdfDownload": True},
            )
            assert share.status_code == 201, share.text
            share_token = share.json()["shareToken"]

            pub_view = tc.get(
                f"/api/v1/public/quotations/{share_token}",
                headers={"X-Forwarded-For": "198.51.100.73"},
            )
            assert pub_view.status_code == 200, pub_view.text

            pub_resp = tc.post(
                f"/api/v1/public/quotations/{share_token}/respond",
                headers={"X-Forwarded-For": "198.51.100.74"},
                json={
                    "responseType": "Accepted",
                    "responderName": "Stage1 Buyer",
                    "responderEmail": f"buyer-{run_tag}@example.test",
                    "comment": "Approved in Stage 1 test",
                },
            )
            assert pub_resp.status_code == 200, pub_resp.text
            assert pub_resp.json()["status"] == "Accepted"

            conv = tc.post(f"/api/v1/quotations/{quo_id}/convert", headers=hdrs)
            assert conv.status_code == 201, conv.text
    finally:
        _cleanup_temporary_orgs_and_users(created_org_ids, created_user_ids)
