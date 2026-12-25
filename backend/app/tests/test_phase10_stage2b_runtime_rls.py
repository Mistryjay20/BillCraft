"""Phase 10 — Step 5B Stage 2B: FastAPI Runtime RLS Integration & Full Regression Suite.

Exercises every major BillCraft API workflow, multi-tenant isolation boundary,
public quotation token boundary, privilege-escalation defense, and pooled-connection
GUC non-leakage guarantee while FastAPI runs live against the restricted
`billcraft_app` PostgreSQL role on the non-production Supabase testing project.

Opt-in via environment variable `RUN_LIVE_SUPABASE_STAGE2B_TESTS=1`.
Cleans up ONLY temporary test records (via `DIRECT_DATABASE_URL` admin role) and
temporary test storage objects in `finally`.
"""

import base64
from datetime import date, datetime, timedelta, timezone
import hashlib
import os
import struct
import uuid
import zlib

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import SessionLocal, build_engine_kwargs, engine
from app.core.rls import clear_rls_context, set_rls_context
from app.main import app as fastapi_app
from app.models.entities import DocumentFile
from app.services import document_service

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_SUPABASE_STAGE2B_TESTS") != "1",
    reason="Stage 2B live FastAPI runtime RLS tests run only when RUN_LIVE_SUPABASE_STAGE2B_TESTS=1.",
)


def _make_valid_png(width: int = 4, height: int = 4, rgb: tuple[int, int, int] = (37, 99, 235)) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    row = b"\x00" + bytes(rgb) * width
    idat = _chunk(b"IDAT", zlib.compress(row * height))
    iend = _chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


def _auth_headers(token: str, org_id: str | None = None, ip: str = "198.51.100.88") -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Forwarded-For": ip,
    }
    if org_id is not None:
        headers["X-Organization-Id"] = org_id
    return headers


def _extract_list(payload) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("items", "organizations", "members", "versions", "payments", "history", "shareLinks", "categories"):
            if key in payload and isinstance(payload[key], list):
                return payload[key]
    raise AssertionError(f"Expected list or list envelope, got: {type(payload)} keys={list(payload.keys()) if isinstance(payload, dict) else ''}")


def _admin_engine():
    mig_url, mig_kwargs = build_engine_kwargs(settings, for_migrations=True)
    mig_kwargs["poolclass"] = NullPool
    return create_engine(mig_url, **mig_kwargs)


def _cleanup_temporary_orgs_and_users(org_ids: list[str], user_ids: list[str]) -> None:
    """Delete ONLY temporary test orgs and users created during this test run via admin role."""
    if not org_ids and not user_ids:
        return
    admin = _admin_engine()
    try:
        with admin.begin() as conn:
            if org_ids:
                org_uuids = [uuid.UUID(oid) for oid in org_ids]
                for stmt in (
                    "DELETE FROM invoice_payments WHERE organization_id = ANY(:oids)",
                    "DELETE FROM invoice_tax_breakdowns WHERE invoice_id IN (SELECT id FROM invoices WHERE organization_id = ANY(:oids))",
                    "DELETE FROM invoice_items WHERE invoice_id IN (SELECT id FROM invoices WHERE organization_id = ANY(:oids))",
                    "DELETE FROM quotation_responses WHERE organization_id = ANY(:oids)",
                    "DELETE FROM quotation_share_links WHERE organization_id = ANY(:oids)",
                    "DELETE FROM quotation_status_history WHERE organization_id = ANY(:oids)",
                    "DELETE FROM quotation_items WHERE quotation_id IN (SELECT id FROM quotations WHERE organization_id = ANY(:oids))",
                    "DELETE FROM document_shares WHERE organization_id = ANY(:oids)",
                    "DELETE FROM document_files WHERE organization_id = ANY(:oids)",
                    "DELETE FROM document_sequences WHERE organization_id = ANY(:oids)",
                    "DELETE FROM invoices WHERE organization_id = ANY(:oids)",
                    "DELETE FROM quotations WHERE organization_id = ANY(:oids)",
                    "DELETE FROM template_versions WHERE template_id IN (SELECT id FROM templates WHERE organization_id = ANY(:oids))",
                    "DELETE FROM templates WHERE organization_id = ANY(:oids)",
                    "DELETE FROM customer_addresses WHERE customer_id IN (SELECT id FROM customers WHERE organization_id = ANY(:oids))",
                    "DELETE FROM customers WHERE organization_id = ANY(:oids)",
                    "DELETE FROM products WHERE organization_id = ANY(:oids)",
                    "DELETE FROM product_categories WHERE organization_id = ANY(:oids)",
                    "DELETE FROM audit_logs WHERE organization_id = ANY(:oids)",
                    "DELETE FROM business_profiles WHERE organization_id = ANY(:oids)",
                    "DELETE FROM organization_settings WHERE organization_id = ANY(:oids)",
                    "DELETE FROM organization_users WHERE organization_id = ANY(:oids)",
                    "DELETE FROM organizations WHERE id = ANY(:oids)",
                ):
                    conn.execute(text(stmt), {"oids": org_uuids})
            if user_ids:
                user_uuids = [uuid.UUID(uid) for uid in user_ids]
                conn.execute(text("DELETE FROM refresh_tokens WHERE user_id = ANY(:uids)"), {"uids": user_uuids})
                conn.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": user_uuids})
    finally:
        admin.dispose()


def _collect_storage_keys_for_orgs(org_ids: list[str]) -> list[str]:
    if not org_ids:
        return []
    admin = _admin_engine()
    try:
        with admin.connect() as conn:
            org_uuids = [uuid.UUID(oid) for oid in org_ids]
            rows = conn.execute(
                text("SELECT storage_key FROM public.document_files WHERE organization_id = ANY(:oids)"),
                {"oids": org_uuids},
            ).scalars().all()
            return [r for r in rows if r]
    finally:
        admin.dispose()


@pytest.fixture(scope="module")
def stage2b_env():
    assert settings.ENVIRONMENT != "production", "Refusing to run Stage 2B tests in production."
    document_service.reset_storage_cache()
    storage = document_service.get_storage()

    state: dict = {
        "run_tag": uuid.uuid4().hex[:10],
        "org_ids": [],
        "user_ids": [],
        "storage_keys": set(),
    }

    with TestClient(fastapi_app) as tc:
        state["client"] = tc
        try:
            yield state
        finally:
            # Discover every DocumentFile storage_key created for temporary test orgs
            for key in _collect_storage_keys_for_orgs(state["org_ids"]):
                state["storage_keys"].add(key)
            for key in sorted(state["storage_keys"]):
                try:
                    storage.delete_bytes(key)
                except Exception:
                    pass
            _cleanup_temporary_orgs_and_users(state["org_ids"], state["user_ids"])


def test_01_db_roles_tls_and_health_endpoints(stage2b_env):
    tc: TestClient = stage2b_env["client"]

    # 1. Verify FastAPI runtime engine uses restricted billcraft_app role over TLS
    with engine.connect() as conn:
        role_row = conn.execute(
            text(
                """
                SELECT
                    current_user,
                    session_user,
                    r.rolsuper,
                    r.rolbypassrls,
                    r.rolcreatedb,
                    r.rolcreaterole
                FROM pg_roles r
                WHERE r.rolname = current_user
                """
            )
        ).one()
        assert role_row[0] == "billcraft_app"
        assert role_row[1] == "billcraft_app"
        assert role_row[2] is False  # NOSUPERUSER
        assert role_row[3] is False  # NOBYPASSRLS
        assert role_row[4] is False  # NOCREATEDB
        assert role_row[5] is False  # NOCREATEROLE

        # billcraft_app MUST NOT have access to alembic_version
        with pytest.raises(ProgrammingError):
            conn.execute(text("SELECT version_num FROM public.alembic_version"))
        conn.rollback()

    # 2. Verify Alembic migration connection uses privileged postgres role
    admin = _admin_engine()
    try:
        with admin.connect() as conn:
            mig_user = conn.execute(text("SELECT current_user")).scalar_one()
            alembic_rev = conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
            assert mig_user == "postgres"
            assert alembic_rev == "0007_phase10_billcraft_app_rls"
    finally:
        admin.dispose()

    # 3. Verify all FastAPI health endpoints pass under billcraft_app without needing alembic_version
    r_health = tc.get("/api/v1/health")
    assert r_health.status_code == 200, r_health.text
    assert r_health.json()["status"] == "ok"

    r_db = tc.get("/api/v1/health/db")
    assert r_db.status_code == 200, r_db.text
    assert r_db.json()["status"] == "ok"

    r_storage = tc.get("/api/v1/health/storage")
    assert r_storage.status_code == 200, r_storage.text
    assert r_storage.json() == {"status": "ok", "driver": "supabase", "detail": "ok"}

    r_ready = tc.get("/api/v1/health/ready")
    assert r_ready.status_code == 200, r_ready.text
    assert r_ready.json()["status"] == "ready"


def test_02_auth_registration_login_refresh_rotation_and_logout(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]

    email_a = f"stage2b-orga-{tag}@example.test"
    email_b = f"stage2b-orgb-{tag}@example.test"
    password = "Stage2B#Password2026"

    # Register Org A
    reg_a = tc.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": "198.51.100.1"},
        json={
            "email": email_a,
            "password": password,
            "fullName": "Stage2B Owner A",
            "organizationName": f"Stage2B Org A {tag}",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    body_a = reg_a.json()
    org_a = body_a["organizations"][0]["id"]
    user_a = body_a["user"]["id"]
    stage2b_env["org_ids"].append(org_a)
    stage2b_env["user_ids"].append(user_a)

    # Register Org B
    reg_b = tc.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": "198.51.100.2"},
        json={
            "email": email_b,
            "password": password,
            "fullName": "Stage2B Owner B",
            "organizationName": f"Stage2B Org B {tag}",
        },
    )
    assert reg_b.status_code == 201, reg_b.text
    body_b = reg_b.json()
    org_b = body_b["organizations"][0]["id"]
    user_b = body_b["user"]["id"]
    stage2b_env["org_ids"].append(org_b)
    stage2b_env["user_ids"].append(user_b)

    # /auth/me under tenant RLS
    me_a = tc.get("/api/v1/auth/me", headers=_auth_headers(body_a["accessToken"], ip="198.51.100.3"))
    assert me_a.status_code == 200, me_a.text
    assert me_a.json()["user"]["email"] == email_a
    assert len(me_a.json()["organizations"]) == 1
    assert me_a.json()["organizations"][0]["id"] == org_a

    # Refresh token rotation + replay attack revocation
    rt1 = body_a["refreshToken"]
    ref1 = tc.post("/api/v1/auth/refresh", headers={"X-Forwarded-For": "198.51.100.4"}, json={"refreshToken": rt1})
    assert ref1.status_code == 200, ref1.text
    rt2 = ref1.json()["refreshToken"]
    assert rt2 != rt1

    # Replaying old rt1 must fail (401) and revoke the entire family (including rt2)
    replay = tc.post("/api/v1/auth/refresh", headers={"X-Forwarded-For": "198.51.100.5"}, json={"refreshToken": rt1})
    assert replay.status_code == 401
    revoked_rt2 = tc.post("/api/v1/auth/refresh", headers={"X-Forwarded-For": "198.51.100.6"}, json={"refreshToken": rt2})
    assert revoked_rt2.status_code == 401

    # Login fresh + logout invalidation
    login_a = tc.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "198.51.100.7"},
        json={"email": email_a, "password": password},
    )
    assert login_a.status_code == 200, login_a.text
    logout_rt = login_a.json()["refreshToken"]
    logout_res = tc.post("/api/v1/auth/logout", json={"refreshToken": logout_rt})
    assert logout_res.status_code == 200, logout_res.text
    after_logout = tc.post("/api/v1/auth/refresh", headers={"X-Forwarded-For": "198.51.100.8"}, json={"refreshToken": logout_rt})
    assert after_logout.status_code == 401

    # Login again to keep active tokens for subsequent workflow tests
    login_a2 = tc.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "198.51.100.9"},
        json={"email": email_a, "password": password},
    )
    assert login_a2.status_code == 200, login_a2.text
    stage2b_env["tok_a"] = login_a2.json()["accessToken"]
    stage2b_env["org_a"] = org_a
    stage2b_env["user_a"] = user_a
    stage2b_env["tok_b"] = body_b["accessToken"]
    stage2b_env["org_b"] = org_b
    stage2b_env["user_b"] = user_b


def test_03_organizations_rbac_profile_settings_and_audit_logs(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]
    tok_a = stage2b_env["tok_a"]
    org_a = stage2b_env["org_a"]
    hdr_a = _auth_headers(tok_a, org_a, ip="198.51.100.11")

    # Create a second organization for Owner A
    create_org2 = tc.post(
        "/api/v1/organizations",
        headers=_auth_headers(tok_a, ip="198.51.100.12"),
        json={"name": f"Stage2B Secondary Org {tag}", "state": "Maharashtra", "gstin": "27AABCU9603R1ZM"},
    )
    assert create_org2.status_code == 201, create_org2.text
    org_a2 = create_org2.json()["id"]
    stage2b_env["org_ids"].append(org_a2)

    orgs_list = tc.get("/api/v1/organizations", headers=_auth_headers(tok_a, ip="198.51.100.13"))
    assert orgs_list.status_code == 200, orgs_list.text
    org_ids_returned = {o["id"] for o in _extract_list(orgs_list.json())}
    assert {org_a, org_a2}.issubset(org_ids_returned)
    assert stage2b_env["org_b"] not in org_ids_returned

    # Invite a new member into Org A
    staff_email = f"stage2b-staff-{tag}@example.test"
    staff_pass = "StaffPass#2026"
    invite = tc.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=hdr_a,
        json={"email": staff_email, "fullName": "Stage2B Staff", "role": "Staff", "password": staff_pass},
    )
    assert invite.status_code == 201, invite.text
    member_id = invite.json()["id"]
    stage2b_env["user_ids"].append(invite.json()["userId"])

    members = tc.get(f"/api/v1/organizations/{org_a}/members", headers=hdr_a)
    assert members.status_code == 200, members.text
    assert any(m["email"] == staff_email and m["role"] == "Staff" for m in _extract_list(members.json()))

    # Update invited member's role to Viewer and verify RBAC blocks write operations
    upd_role = tc.put(
        f"/api/v1/organizations/{org_a}/members/{member_id}",
        headers=hdr_a,
        json={"role": "Viewer"},
    )
    assert upd_role.status_code == 200, upd_role.text
    assert upd_role.json()["role"] == "Viewer"

    staff_login = tc.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "198.51.100.14"},
        json={"email": staff_email, "password": staff_pass},
    )
    assert staff_login.status_code == 200, staff_login.text
    viewer_hdr = _auth_headers(staff_login.json()["accessToken"], org_a, ip="198.51.100.15")
    viewer_write = tc.post(
        "/api/v1/customers",
        headers=viewer_hdr,
        json={"customerName": "Blocked By Viewer RBAC", "phone": "9000011111"},
    )
    assert viewer_write.status_code == 403

    # Business profile GET & PUT
    bp_get = tc.get(f"/api/v1/organizations/{org_a}/business-profile", headers=hdr_a)
    assert bp_get.status_code == 200, bp_get.text

    bp_put = tc.put(
        f"/api/v1/organizations/{org_a}/business-profile",
        headers=hdr_a,
        json={
            "businessName": f"Stage2B Org A Trading {tag}",
            "gstin": "24AABCU9603R1ZM",
            "state": "Gujarat",
            "stateCode": "24",
            "phone": "9876543210",
            "email": f"billing-orga-{tag}@example.test",
            "address": "101 Tech Park, Ahmedabad",
            "city": "Ahmedabad",
            "pincode": "380015",
        },
    )
    assert bp_put.status_code == 200, bp_put.text
    assert bp_put.json()["gstin"] == "24AABCU9603R1ZM"

    # Org settings GET & PUT (also verifies audit_logs insert & read under RLS)
    set_get = tc.get(f"/api/v1/organizations/{org_a}/settings", headers=hdr_a)
    assert set_get.status_code == 200, set_get.text

    set_put = tc.put(
        f"/api/v1/organizations/{org_a}/settings",
        headers=hdr_a,
        json={
            "settings": {
                "invoicePrefix": "INV-S2B",
                "quotationPrefix": "QTN-S2B",
                "defaultPaymentTerms": "Net 15 Days",
                "defaultPaymentTermsDays": 15,
            }
        },
    )
    assert set_put.status_code == 200, set_put.text
    assert set_put.json()["settings"]["invoicePrefix"] == "INV-S2B"
    assert len(set_put.json()["auditLogs"]) >= 1


def test_04_catalog_customers_addresses_categories_and_products(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], stage2b_env["org_a"], ip="198.51.100.21")

    # Customer create with initial billing address
    c_create = tc.post(
        "/api/v1/customers",
        headers=hdr_a,
        json={
            "customerName": f"Alpha Buyer {tag}",
            "businessName": f"Alpha Enterprises {tag}",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "9825012345",
            "email": f"alpha-{tag}@example.test",
            "gstin": "24AAACR5055K1Z5",
            "state": "Gujarat",
            "stateCode": "24",
            "addresses": [
                {
                    "addressType": "Billing",
                    "label": "HQ",
                    "line1": "200 SG Highway",
                    "city": "Ahmedabad",
                    "state": "Gujarat",
                    "pincode": "380054",
                    "isDefault": True,
                }
            ],
        },
    )
    assert c_create.status_code == 201, c_create.text
    cust_id = c_create.json()["id"]
    stage2b_env["cust_a"] = cust_id

    c_list = tc.get("/api/v1/customers", headers=hdr_a)
    assert c_list.status_code == 200, c_list.text
    assert any(c["id"] == cust_id for c in _extract_list(c_list.json()))

    c_get = tc.get(f"/api/v1/customers/{cust_id}", headers=hdr_a)
    assert c_get.status_code == 200, c_get.text
    assert len(c_get.json()["addresses"]) == 1

    c_upd = tc.put(f"/api/v1/customers/{cust_id}", headers=hdr_a, json={"notes": "Priority GST buyer"})
    assert c_upd.status_code == 200, c_upd.text
    assert c_upd.json()["notes"] == "Priority GST buyer"

    # Customer address CRUD
    addr_add = tc.post(
        f"/api/v1/customers/{cust_id}/addresses",
        headers=hdr_a,
        json={
            "addressType": "Shipping",
            "label": "Warehouse 1",
            "line1": "Plot 45 GIDC",
            "city": "Surat",
            "state": "Gujarat",
            "pincode": "395003",
        },
    )
    assert addr_add.status_code == 201, addr_add.text
    addr_id = addr_add.json()["id"]

    addr_upd = tc.put(
        f"/api/v1/customers/{cust_id}/addresses/{addr_id}",
        headers=hdr_a,
        json={
            "addressType": "Shipping",
            "label": "Warehouse 1 Updated",
            "line1": "Plot 45 GIDC Phase 2",
            "city": "Surat",
            "state": "Gujarat",
            "pincode": "395003",
        },
    )
    assert addr_upd.status_code == 200, addr_upd.text
    assert addr_upd.json()["label"] == "Warehouse 1 Updated"

    addr_del = tc.delete(f"/api/v1/customers/{cust_id}/addresses/{addr_id}", headers=hdr_a)
    assert addr_del.status_code == 200, addr_del.text

    # Customer archive/delete on a throwaway customer
    c_temp = tc.post("/api/v1/customers", headers=hdr_a, json={"customerName": f"Temp Delete Cust {tag}", "phone": "9825099999"})
    assert c_temp.status_code == 201, c_temp.text
    c_del = tc.delete(f"/api/v1/customers/{c_temp.json()['id']}?permanent=true", headers=hdr_a)
    assert c_del.status_code == 200, c_del.text

    # Product categories CRUD
    cat_create = tc.post(
        "/api/v1/categories",
        headers=hdr_a,
        json={"name": f"Cloud Services {tag}", "description": "Managed SaaS services"},
    )
    assert cat_create.status_code == 201, cat_create.text
    cat_id = cat_create.json()["id"]

    cat_upd = tc.put(f"/api/v1/categories/{cat_id}", headers=hdr_a, json={"description": "Updated SaaS services"})
    assert cat_upd.status_code == 200, cat_upd.text

    cats = tc.get("/api/v1/categories", headers=hdr_a)
    assert cats.status_code == 200 and any(c["id"] == cat_id for c in _extract_list(cats.json()))

    # Throwaway category delete
    cat_tmp = tc.post("/api/v1/categories", headers=hdr_a, json={"name": f"Temp Cat {tag}"})
    assert cat_tmp.status_code == 201
    assert tc.delete(f"/api/v1/categories/{cat_tmp.json()['id']}", headers=hdr_a).status_code == 200

    # Product CRUD
    p_create = tc.post(
        "/api/v1/products",
        headers=hdr_a,
        json={
            "productName": f"Annual Support Plan {tag}",
            "productCode": f"SUP-{tag[:6].upper()}",
            "itemType": "service",
            "hsnSac": "998314",
            "unit": "Nos",
            "price": 5000,
            "gstRate": 18,
            "category": f"Cloud Services {tag}",
        },
    )
    assert p_create.status_code == 201, p_create.text
    prod_id = p_create.json()["id"]
    stage2b_env["prod_a"] = prod_id

    p_upd = tc.put(f"/api/v1/products/{prod_id}", headers=hdr_a, json={"price": 5500})
    assert p_upd.status_code == 200, p_upd.text
    assert float(p_upd.json()["price"]) == 5500.0

    p_list = tc.get("/api/v1/products", headers=hdr_a)
    assert p_list.status_code == 200 and any(p["id"] == prod_id for p in _extract_list(p_list.json()))

    p_tmp = tc.post(
        "/api/v1/products",
        headers=hdr_a,
        json={"productName": f"Temp Prod {tag}", "productCode": f"TMP-{tag[:6].upper()}", "price": 100},
    )
    assert p_tmp.status_code == 201
    assert tc.delete(f"/api/v1/products/{p_tmp.json()['id']}?permanent=true", headers=hdr_a).status_code == 200


def test_05_templates_versioning_duplication_and_preview(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], stage2b_env["org_a"], ip="198.51.100.31")

    tpl_list = tc.get("/api/v1/templates", headers=hdr_a)
    assert tpl_list.status_code == 200, tpl_list.text
    items = _extract_list(tpl_list.json())
    assert len(items) >= 1
    seeded_tpl_id = items[0]["id"]
    stage2b_env["tpl_a"] = seeded_tpl_id

    # Create custom template
    tpl_create = tc.post(
        "/api/v1/templates",
        headers=hdr_a,
        json={
            "name": f"Stage2B Custom Invoice {tag}",
            "description": "Custom v1",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "orientation": "portrait"},
            "styling": {"primaryColor": "#1d4ed8"},
        },
    )
    assert tpl_create.status_code == 201, tpl_create.text
    custom_tpl_id = tpl_create.json()["id"]

    # Update template -> creates version 2
    tpl_upd = tc.put(
        f"/api/v1/templates/{custom_tpl_id}",
        headers=hdr_a,
        json={"description": "Custom v2", "styling": {"primaryColor": "#0f766e"}},
    )
    assert tpl_upd.status_code == 200, tpl_upd.text

    # List versions & restore version 1
    versions = tc.get(f"/api/v1/templates/{custom_tpl_id}/versions", headers=hdr_a)
    assert versions.status_code == 200, versions.text
    assert len(_extract_list(versions.json())) >= 2

    restore = tc.post(f"/api/v1/templates/{custom_tpl_id}/versions/1/restore", headers=hdr_a)
    assert restore.status_code == 200, restore.text

    # Duplicate & delete duplicated template
    dup = tc.post(f"/api/v1/templates/{custom_tpl_id}/duplicate", headers=hdr_a)
    assert dup.status_code == 201, dup.text
    dup_id = dup.json()["id"]
    del_dup = tc.delete(f"/api/v1/templates/{dup_id}", headers=hdr_a)
    assert del_dup.status_code == 200, del_dup.text

    # HTML preview
    prev = tc.post(
        "/api/v1/templates/preview-html",
        headers=hdr_a,
        json={"documentNumber": "INV-PREVIEW-01", "documentType": "gst_invoice"},
    )
    assert prev.status_code == 200, prev.text
    assert "<html" in prev.json()["html"].lower()


def test_06_invoice_lifecycle_pdf_whatsapp_payments_and_reversal(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], stage2b_env["org_a"], ip="198.51.100.41")
    cust_a = stage2b_env["cust_a"]
    tpl_a = stage2b_env["tpl_a"]
    prod_a = stage2b_env["prod_a"]
    today_iso = date.today().isoformat()

    # Tax config & calculate preview
    assert tc.get("/api/v1/tax/config", headers=hdr_a).status_code == 200
    calc = tc.post(
        "/api/v1/tax/calculate",
        headers=hdr_a,
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat",
            "items": [{"name": "Test Item", "quantity": 2, "unitPrice": 1000, "gstRate": 18}],
        },
    )
    assert calc.status_code == 200, calc.text

    # Draft invoice: create -> update -> delete
    inv_draft = tc.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={
            "customerId": cust_a,
            "templateId": tpl_a,
            "issueDate": today_iso,
            "dueDate": today_iso,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": False,
            "items": [{"productId": prod_a, "name": "Draft Line", "hsnSac": "998314", "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
        },
    )
    assert inv_draft.status_code == 201, inv_draft.text
    draft_id = inv_draft.json()["id"]
    assert inv_draft.json()["status"] == "Draft"

    upd_draft = tc.put(f"/api/v1/invoices/{draft_id}", headers=hdr_a, json={"notes": "Updated draft note"})
    assert upd_draft.status_code == 200, upd_draft.text
    assert upd_draft.json()["id"] == draft_id
    assert upd_draft.json()["status"] == "Draft"
    get_draft = tc.get(f"/api/v1/invoices/{draft_id}", headers=hdr_a)
    assert get_draft.status_code == 200 and get_draft.json()["notes"] == "Updated draft note"

    del_draft = tc.delete(f"/api/v1/invoices/{draft_id}", headers=hdr_a)
    assert del_draft.status_code == 200, del_draft.text
    assert tc.get(f"/api/v1/invoices/{draft_id}", headers=hdr_a).status_code == 404

    # Issued invoice: create -> issue -> PDF generate -> PDF download -> WhatsApp share -> payment -> reversal
    inv_create = tc.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={
            "customerId": cust_a,
            "templateId": tpl_a,
            "issueDate": today_iso,
            "dueDate": today_iso,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": False,
            "items": [{"productId": prod_a, "name": "Annual Support Plan", "hsnSac": "998314", "quantity": 1, "unitPrice": 5000, "gstRate": 18}],
        },
    )
    assert inv_create.status_code == 201, inv_create.text
    inv_id = inv_create.json()["id"]
    stage2b_env["inv_a"] = inv_id

    inv_issue = tc.post(f"/api/v1/invoices/{inv_id}/issue", headers=hdr_a)
    assert inv_issue.status_code == 200, inv_issue.text
    assert inv_issue.json()["status"] == "Issued"
    assert inv_issue.json()["invoiceNumber"].startswith("INV-S2B")

    # Generate PDF & store in Supabase Storage
    gen = tc.post(f"/api/v1/documents/{inv_id}/generate", headers=hdr_a, json={"kind": "invoice"})
    assert gen.status_code == 201, gen.text
    assert gen.json()["sizeBytes"] > 500

    # Download PDF
    dl = tc.get(f"/api/v1/documents/{inv_id}/download?kind=invoice", headers=hdr_a)
    assert dl.status_code == 200, dl.text
    assert dl.content.startswith(b"%PDF-")

    # WhatsApp share (writes DocumentShare + AuditLog across commits)
    wa = tc.post(f"/api/v1/documents/{inv_id}/share", headers=hdr_a, json={"phone": "9825012345", "kind": "invoice"})
    assert wa.status_code == 200, wa.text
    assert "wa.me" in wa.json()["whatsappUrl"]

    # Record payment, list payments, reverse payment
    pay_rec = tc.post(
        f"/api/v1/invoices/{inv_id}/payments",
        headers=hdr_a,
        json={"amount": 2000, "paymentDate": today_iso, "paymentMethod": "UPI", "referenceNumber": "UTR-S2B-001"},
    )
    assert pay_rec.status_code == 200, pay_rec.text
    pay_list = tc.get(f"/api/v1/invoices/{inv_id}/payments", headers=hdr_a)
    assert pay_list.status_code == 200, pay_list.text
    payments = _extract_list(pay_list.json())
    assert len(payments) == 1
    payment_id = payments[0]["id"]
    stage2b_env["payment_a"] = payment_id

    pay_rev = tc.post(
        f"/api/v1/invoices/{inv_id}/payments/{payment_id}/reverse",
        headers=hdr_a,
        json={"reason": "Stage 2B reversal test"},
    )
    assert pay_rev.status_code == 200, pay_rev.text

    # Cancel a separate issued unpaid invoice
    inv_cancel_src = tc.post(
        "/api/v1/invoices",
        headers=hdr_a,
        json={
            "customerId": cust_a,
            "templateId": tpl_a,
            "issueDate": today_iso,
            "dueDate": today_iso,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "items": [{"name": "Cancellable Item", "hsnSac": "998314", "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        },
    )
    assert inv_cancel_src.status_code == 201, inv_cancel_src.text
    inv_cancelled = tc.post(f"/api/v1/invoices/{inv_cancel_src.json()['id']}/cancel", headers=hdr_a)
    assert inv_cancelled.status_code == 200, inv_cancelled.text
    assert inv_cancelled.json()["status"] == "Cancelled"


def test_07_quotation_lifecycle_public_share_response_and_conversion(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], stage2b_env["org_a"], ip="198.51.100.51")
    cust_a = stage2b_env["cust_a"]
    tpl_a = stage2b_env["tpl_a"]
    today_iso = date.today().isoformat()
    valid_until = (date.today() + timedelta(days=14)).isoformat()

    # Draft quotation: create -> update -> delete
    q_draft = tc.post(
        "/api/v1/quotations",
        headers=hdr_a,
        json={
            "customerId": cust_a,
            "templateId": tpl_a,
            "issueDate": today_iso,
            "validUntil": valid_until,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "items": [{"name": "Draft Quote Item", "hsnSac": "998314", "quantity": 1, "unitPrice": 1200, "gstRate": 18}],
        },
    )
    assert q_draft.status_code == 201, q_draft.text
    q_draft_id = q_draft.json()["id"]
    assert tc.put(f"/api/v1/quotations/{q_draft_id}", headers=hdr_a, json={"notes": "Updated draft quote"}).status_code == 200
    assert tc.delete(f"/api/v1/quotations/{q_draft_id}", headers=hdr_a).status_code == 200
    assert tc.get(f"/api/v1/quotations/{q_draft_id}", headers=hdr_a).status_code == 404

    # Create & issue quotation
    q_create = tc.post(
        "/api/v1/quotations",
        headers=hdr_a,
        json={
            "customerId": cust_a,
            "templateId": tpl_a,
            "issueDate": today_iso,
            "validUntil": valid_until,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "items": [{"name": "Quotation Consulting", "hsnSac": "998314", "quantity": 2, "unitPrice": 2500, "gstRate": 18}],
        },
    )
    assert q_create.status_code == 201, q_create.text
    quo_id = q_create.json()["id"]
    stage2b_env["quo_a"] = quo_id

    q_issue = tc.post(f"/api/v1/quotations/{quo_id}/issue", headers=hdr_a, json={"status": "Sent"})
    assert q_issue.status_code == 200, q_issue.text
    assert q_issue.json()["status"] == "Sent"

    # Follow-up, history, analytics
    fu = tc.put(
        f"/api/v1/quotations/{quo_id}/follow-up",
        headers=hdr_a,
        json={"followUpDate": valid_until, "followUpNotes": "Check with procurement"},
    )
    assert fu.status_code == 200, fu.text

    hist = tc.get(f"/api/v1/quotations/{quo_id}/history", headers=hdr_a)
    assert hist.status_code == 200 and len(_extract_list(hist.json())) >= 1

    an = tc.get("/api/v1/quotations/analytics", headers=hdr_a)
    assert an.status_code == 200

    # Create share link
    share_create = tc.post(
        f"/api/v1/quotations/{quo_id}/share-links",
        headers=hdr_a,
        json={"expiresInDays": 7, "allowPdfDownload": True},
    )
    assert share_create.status_code == 201, share_create.text
    share_token = share_create.json()["shareToken"]
    share_link_id = share_create.json()["id"]
    stage2b_env["share_token_a"] = share_token

    share_list = tc.get(f"/api/v1/quotations/{quo_id}/share-links", headers=hdr_a)
    assert share_list.status_code == 200 and any(s["id"] == share_link_id for s in _extract_list(share_list.json()))

    # Public quotation view (NO Authorization header — exercises public_quotation RLS context)
    pub_view = tc.get(f"/api/v1/public/quotations/{share_token}", headers={"X-Forwarded-For": "198.51.100.52"})
    assert pub_view.status_code == 200, pub_view.text
    assert pub_view.json()["quotationNumber"] == q_issue.json()["quotationNumber"]
    assert pub_view.json()["status"] == "Sent"

    # Public quotation PDF download (NO Authorization header)
    pub_pdf = tc.get(f"/api/v1/public/quotations/{share_token}/pdf", headers={"X-Forwarded-For": "198.51.100.53"})
    assert pub_pdf.status_code == 200, pub_pdf.text
    assert pub_pdf.content.startswith(b"%PDF-")

    # Public customer acceptance (NO Authorization header)
    pub_resp = tc.post(
        f"/api/v1/public/quotations/{share_token}/respond",
        headers={"X-Forwarded-For": "198.51.100.54"},
        json={
            "responseType": "Accepted",
            "responderName": "Alpha Procurement",
            "responderEmail": "proc@example.test",
            "comment": "Approved for invoicing",
        },
    )
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.json()["status"] == "Accepted"
    assert pub_resp.json()["customerResponseStatus"] == "Accepted"

    # Invalid public token returns 404
    bad_pub = tc.get("/api/v1/public/quotations/invalid-nonexistent-token-xyz", headers={"X-Forwarded-For": "198.51.100.55"})
    assert bad_pub.status_code == 404

    # Revoke a second share link and verify revoked token returns 410
    share_create2 = tc.post(
        f"/api/v1/quotations/{quo_id}/share-links",
        headers=hdr_a,
        json={"expiresInDays": 7, "allowPdfDownload": True},
    )
    assert share_create2.status_code == 201
    tok_revoked = share_create2.json()["shareToken"]
    rev_res = tc.delete(f"/api/v1/quotations/{quo_id}/share-links/{share_create2.json()['id']}", headers=hdr_a)
    assert rev_res.status_code == 200
    pub_revoked = tc.get(f"/api/v1/public/quotations/{tok_revoked}", headers={"X-Forwarded-For": "198.51.100.56"})
    assert pub_revoked.status_code == 410

    # Convert accepted quotation to invoice
    conv = tc.post(f"/api/v1/quotations/{quo_id}/convert", headers=hdr_a)
    assert conv.status_code == 201, conv.text
    assert conv.json()["invoiceId"]
    assert conv.json()["quotationStatus"] == "Converted to Invoice"


def test_08_files_storage_and_reporting_search_exports(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], stage2b_env["org_a"], ip="198.51.100.61")

    # Upload attachment & signature, verify download bytes match
    png_bytes = _make_valid_png(4, 4, (37, 99, 235))
    up_att = tc.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=hdr_a,
        files={"file": ("stage2b-att.png", png_bytes, "image/png")},
    )
    assert up_att.status_code == 201, up_att.text
    att_id = up_att.json()["fileId"]
    stage2b_env["file_a"] = att_id

    dl_att = tc.get(f"/api/v1/files/{att_id}", headers=hdr_a)
    assert dl_att.status_code == 200 and dl_att.content == png_bytes

    sig_bytes = _make_valid_png(6, 3, (15, 23, 42))
    up_sig = tc.post(
        "/api/v1/files/signature",
        headers=hdr_a,
        json={"dataUrl": f"data:image/png;base64,{base64.b64encode(sig_bytes).decode('ascii')}", "fileName": "stage2b-sig.png"},
    )
    assert up_sig.status_code == 201, up_sig.text
    dl_sig = tc.get(f"/api/v1/files/{up_sig.json()['fileId']}", headers=hdr_a)
    assert dl_sig.status_code == 200 and dl_sig.content == sig_bytes

    # Reporting, history, sharing-history, global search, CSV export
    for path in (
        "/api/v1/history",
        "/api/v1/sharing-history",
        "/api/v1/reports/dashboard",
        "/api/v1/reports/analytics",
        "/api/v1/reports/sales",
        "/api/v1/reports/invoices",
        "/api/v1/reports/quotations",
        "/api/v1/reports/gst",
        f"/api/v1/search?q={tag}",
    ):
        resp = tc.get(path, headers=hdr_a)
        assert resp.status_code == 200, f"{path} failed: {resp.status_code} {resp.text}"

    csv_exp = tc.get("/api/v1/reports/export?reportType=invoices&format=csv", headers=hdr_a)
    assert csv_exp.status_code == 200, csv_exp.text
    assert "text/csv" in csv_exp.headers.get("content-type", "")
    assert "INV-S2B" in csv_exp.text


def test_09_tenant_isolation_security_escalation_and_pool_leak_checks(stage2b_env):
    tc: TestClient = stage2b_env["client"]
    tag = stage2b_env["run_tag"]
    org_a = stage2b_env["org_a"]
    org_b = stage2b_env["org_b"]
    user_a = stage2b_env["user_a"]
    user_b = stage2b_env["user_b"]
    hdr_a = _auth_headers(stage2b_env["tok_a"], org_a, ip="198.51.100.71")
    hdr_b = _auth_headers(stage2b_env["tok_b"], org_b, ip="198.51.100.72")
    today_iso = date.today().isoformat()

    # Seed Org B records to verify bi-directional isolation
    tpl_b = _extract_list(tc.get("/api/v1/templates", headers=hdr_b).json())[0]["id"]
    cust_b = tc.post(
        "/api/v1/customers",
        headers=hdr_b,
        json={"customerName": f"Secret OrgB Buyer {tag}", "phone": "9111122222"},
    ).json()["id"]
    prod_b = tc.post(
        "/api/v1/products",
        headers=hdr_b,
        json={"productName": f"Secret OrgB SKU {tag}", "productCode": f"ORGB-{tag[:5]}", "price": 999},
    ).json()["id"]
    inv_b = tc.post(
        "/api/v1/invoices",
        headers=hdr_b,
        json={
            "customerId": cust_b,
            "templateId": tpl_b,
            "issueDate": today_iso,
            "dueDate": today_iso,
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "items": [{"productId": prod_b, "name": "OrgB Secret Item", "quantity": 1, "unitPrice": 999, "gstRate": 18}],
        },
    ).json()["id"]
    file_b = tc.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=hdr_b,
        files={"file": ("orgb-secret.png", _make_valid_png(3, 3, (16, 185, 129)), "image/png")},
    ).json()["fileId"]

    # 1. Unauthenticated requests MUST return 401
    for path in (
        "/api/v1/auth/me",
        "/api/v1/organizations",
        "/api/v1/customers",
        "/api/v1/invoices",
        "/api/v1/quotations",
        f"/api/v1/files/{stage2b_env['file_a']}",
    ):
        assert tc.get(path).status_code == 401, f"Expected 401 on {path}"

    # 2. Cross-org access (Org A -> Org B resources) MUST return 404
    assert tc.get(f"/api/v1/customers/{cust_b}", headers=hdr_a).status_code == 404
    assert tc.put(f"/api/v1/customers/{cust_b}", headers=hdr_a, json={"notes": "hijack"}).status_code == 404
    assert tc.get(f"/api/v1/invoices/{inv_b}", headers=hdr_a).status_code == 404
    assert tc.get(f"/api/v1/documents/{inv_b}/download?kind=invoice", headers=hdr_a).status_code == 404
    assert tc.get(f"/api/v1/files/{file_b}", headers=hdr_a).status_code == 404

    # Cross-org list / search / export isolation
    assert all(c["id"] != cust_b for c in _extract_list(tc.get("/api/v1/customers", headers=hdr_a).json()))
    assert all(i["id"] != inv_b for i in _extract_list(tc.get("/api/v1/invoices", headers=hdr_a).json()))
    search_a = tc.get("/api/v1/search?q=Secret", headers=hdr_a).json()
    assert "Secret OrgB" not in str(search_a)

    # 3. Spoofed X-Organization-Id MUST return 403
    spoof_hdr = _auth_headers(stage2b_env["tok_a"], org_b, ip="198.51.100.73")
    assert tc.get("/api/v1/customers", headers=spoof_hdr).status_code == 403
    assert tc.get("/api/v1/invoices", headers=spoof_hdr).status_code == 403
    assert tc.get(f"/api/v1/files/{file_b}", headers=spoof_hdr).status_code == 403

    # 4. Missing RLS context on raw billcraft_app session MUST return 0 rows across all tenant tables
    with SessionLocal() as raw_db:
        for table_name in (
            "customers",
            "customer_addresses",
            "product_categories",
            "products",
            "templates",
            "template_versions",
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
            "document_sequences",
            "audit_logs",
            "business_profiles",
            "organization_settings",
            "organizations",
            "organization_users",
            "users",
            "refresh_tokens",
        ):
            cnt = raw_db.execute(text(f"SELECT COUNT(*) FROM public.{table_name}")).scalar_one()
            assert cnt == 0, f"Table {table_name} leaked {cnt} rows with missing RLS context!"

    # 5. Public quotation context with Org A's token hash MUST NOT expose Org B's rows
    tok_hash_a = hashlib.sha256(stage2b_env["share_token_a"].encode("utf-8")).hexdigest()
    with SessionLocal() as pub_db:
        set_rls_context(pub_db, mode="public_quotation", public_token_hash=tok_hash_a)
        visible_links = pub_db.execute(text("SELECT organization_id FROM public.quotation_share_links")).scalars().all()
        assert len(visible_links) == 1
        assert str(visible_links[0]) == org_a
        assert pub_db.execute(text("SELECT COUNT(*) FROM public.customers")).scalar_one() == 0

    # 6. Privilege escalation & append-only immutability checks as billcraft_app
    with SessionLocal() as esc_db:
        set_rls_context(esc_db, org_id=org_a, user_id=user_a, mode="tenant")
        for forbidden_sql in (
            "SELECT version_num FROM public.alembic_version",
            "DELETE FROM public.audit_logs",
            "UPDATE public.audit_logs SET action = 'tampered'",
            "DELETE FROM public.invoice_payments",
            "DELETE FROM public.quotation_status_history",
            "DELETE FROM public.quotation_responses",
            "DELETE FROM public.document_shares",
            "CREATE TABLE public.stage2b_unauth_ddl (id int)",
            "ALTER ROLE billcraft_app BYPASSRLS",
        ):
            with pytest.raises(ProgrammingError):
                esc_db.execute(text(forbidden_sql))
            esc_db.rollback()

    # 7. Pooled connection GUC non-leakage test (single physical connection pool_size=1)
    url, kwargs = build_engine_kwargs(settings, for_migrations=False)
    kwargs.pop("poolclass", None)
    kwargs["pool_size"] = 1
    kwargs["max_overflow"] = 0
    single_pool_engine = create_engine(url, **kwargs)
    SinglePoolSession = sessionmaker(bind=single_pool_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        # Step A: Org A context on pooled connection
        s1 = SinglePoolSession()
        try:
            set_rls_context(s1, org_id=org_a, user_id=user_a, mode="tenant")
            pid1 = s1.execute(text("SELECT pg_backend_pid()")).scalar_one()
            org1 = s1.execute(text("SELECT app_security.current_org_id()")).scalar_one()
            cust_cnt_a = s1.execute(text("SELECT COUNT(*) FROM public.customers")).scalar_one()
            assert str(org1) == org_a
            assert cust_cnt_a >= 1
            s1.commit()
        finally:
            clear_rls_context(s1)
            s1.close()

        # Step B: Reuse SAME pooled connection with NO RLS context -> MUST see 0 rows and NULL org_id
        s2 = SinglePoolSession()
        try:
            pid2 = s2.execute(text("SELECT pg_backend_pid()")).scalar_one()
            org2 = s2.execute(text("SELECT app_security.current_org_id()")).scalar_one()
            cust_cnt_empty = s2.execute(text("SELECT COUNT(*) FROM public.customers")).scalar_one()
            assert pid2 == pid1, "Expected reused physical connection from single-connection pool"
            assert org2 is None, f"GUC leaked across pooled connection: {org2}"
            assert cust_cnt_empty == 0, f"Tenant rows leaked across pooled connection: {cust_cnt_empty}"
        finally:
            clear_rls_context(s2)
            s2.close()

        # Step C: Reuse SAME pooled connection with Org B context AND verify persistence across mid-session commit()
        s3 = SinglePoolSession()
        try:
            set_rls_context(s3, org_id=org_b, user_id=user_b, mode="tenant")
            pid3 = s3.execute(text("SELECT pg_backend_pid()")).scalar_one()
            assert pid3 == pid1
            names_tx1 = s3.execute(text("SELECT customer_name FROM public.customers")).scalars().all()
            assert any("Secret OrgB" in n for n in names_tx1)
            assert all("Alpha Buyer" not in n for n in names_tx1)
            s3.commit()
            # New transaction after commit() MUST automatically re-bind Org B via after_begin listener
            org3_after_commit = s3.execute(text("SELECT app_security.current_org_id()")).scalar_one()
            names_tx2 = s3.execute(text("SELECT customer_name FROM public.customers")).scalars().all()
            assert str(org3_after_commit) == org_b
            assert any("Secret OrgB" in n for n in names_tx2)
            assert all("Alpha Buyer" not in n for n in names_tx2)
        finally:
            clear_rls_context(s3)
            s3.close()

        # Step D: Reuse SAME pooled connection with NO RLS context again -> MUST see 0 rows
        s4 = SinglePoolSession()
        try:
            pid4 = s4.execute(text("SELECT pg_backend_pid()")).scalar_one()
            assert pid4 == pid1
            assert s4.execute(text("SELECT app_security.current_org_id()")).scalar_one() is None
            assert s4.execute(text("SELECT COUNT(*) FROM public.customers")).scalar_one() == 0
        finally:
            clear_rls_context(s4)
            s4.close()
    finally:
        single_pool_engine.dispose()
