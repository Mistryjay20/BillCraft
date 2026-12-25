"""PostgreSQL-backed Phase 2 integration test suite covering all API parity domains."""

import os
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core import database as db_mod
from app.core.config import Settings
from app.core.database import get_db
from app.document_engine.html_renderer import render_document_html
from app.main import app
from app.services import document_service
from app.storage.driver import LocalStorageDriver

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://billcraft:billcraft@127.0.0.1:5432/billcraft_test",
)
BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def pg_engine():
    engine = create_engine(TEST_DB_URL, pool_pre_ping=True, future=True)
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)

    # Ensure alembic env uses TEST_DB_URL via settings override
    old_url = db_mod.settings.DATABASE_URL
    db_mod.settings.DATABASE_URL = TEST_DB_URL
    try:
        command.upgrade(alembic_cfg, "head")
    finally:
        db_mod.settings.DATABASE_URL = old_url

    # Clean all data tables for a deterministic test run
    with engine.begin() as conn:
        tables = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename != 'alembic_version'"
                )
            ).fetchall()
        ]
        if tables:
            conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))

    yield engine
    engine.dispose()


@pytest.fixture()
def client(pg_engine, tmp_path, monkeypatch):
    TestSession = sessionmaker(bind=pg_engine, autoflush=False, autocommit=False, future=True)

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    # Point check_database_connectivity and storage driver to test DB & temp local dir
    monkeypatch.setattr(db_mod, "engine", pg_engine)
    storage_dir = tmp_path / "billcraft-pdfs"
    local_driver = LocalStorageDriver(str(storage_dir))
    monkeypatch.setattr(document_service, "get_storage", lambda: local_driver)
    monkeypatch.setattr(
        "app.core.config.settings",
        Settings(
            DATABASE_URL=TEST_DB_URL,
            STORAGE_DRIVER="local",
            LOCAL_STORAGE_DIR=str(storage_dir),
            S3_BUCKET=None,
            S3_ACCESS_KEY_ID=None,
            S3_SECRET_ACCESS_KEY=None,
        ),
    )

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def _auth_headers(token: str, org_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id:
        headers["X-Organization-Id"] = org_id
    return headers


def test_phase2_end_to_end_postgresql_parity(client: TestClient, pg_engine):
    # 1. Health & PostgreSQL connectivity
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["storageDriver"] == "local"

    r = client.get("/api/v1/health/db")
    assert r.status_code == 200
    assert r.json()["dialect"] == "postgresql"
    assert r.json()["status"] == "ok"

    # Unauthenticated rejection
    assert client.get("/api/v1/invoices").status_code == 401

    # 2. Register Owner A (auto-creates org, business profile, settings, and default GST template)
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner_a@billcraft.in",
            "password": "Password123!",
            "fullName": "Aarav Patel",
            "organizationName": "Shree Enterprises",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    a_data = reg_a.json()
    token_a = a_data["accessToken"]
    refresh_a = a_data["refreshToken"]
    org_a = a_data["organizations"][0]["id"]
    assert a_data["user"]["email"] == "owner_a@billcraft.in"

    # Verify /auth/me & /auth/login
    me_res = client.get("/api/v1/auth/me", headers=_auth_headers(token_a))
    assert me_res.status_code == 200
    assert me_res.json()["user"]["fullName"] == "Aarav Patel"

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "owner_a@billcraft.in", "password": "Password123!"},
    )
    assert login_res.status_code == 200

    # Refresh token rotation & replay defense
    ref_res = client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_a})
    assert ref_res.status_code == 200
    new_refresh_a = ref_res.json()["refreshToken"]
    assert new_refresh_a != refresh_a
    replay_res = client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_a})
    assert replay_res.status_code == 401

    # Register Owner B and verify multi-tenant isolation
    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner_b@billcraft.in",
            "password": "Password123!",
            "fullName": "Neha Shah",
            "organizationName": "Neha Trading",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["accessToken"]
    org_b = reg_b.json()["organizations"][0]["id"]

    # Cross-org header rejected with 403
    assert client.get("/api/v1/templates", headers=_auth_headers(token_b, org_a)).status_code == 403
    assert client.get(f"/api/v1/organizations/{org_a}/settings", headers=_auth_headers(token_b)).status_code == 403

    # Logout with empty body succeeds and token logout revokes
    assert client.post("/api/v1/auth/logout", json={}).status_code == 200
    assert client.post("/api/v1/auth/logout", json={"refreshToken": new_refresh_a}).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refreshToken": new_refresh_a}).status_code == 401

    # 3. Organization creation, member invite, RBAC & settings
    org_list = client.get("/api/v1/organizations", headers=_auth_headers(token_a))
    assert org_list.status_code == 200
    assert len(org_list.json()["items"]) == 1

    # Invite Viewer and Staff to Org A
    inv_viewer = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth_headers(token_a, org_a),
        json={"email": "viewer@billcraft.in", "fullName": "Vikram Viewer", "role": "Viewer", "password": "Viewer123!"},
    )
    assert inv_viewer.status_code == 201
    viewer_member_id = inv_viewer.json()["id"]

    inv_staff = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth_headers(token_a, org_a),
        json={"email": "staff@billcraft.in", "fullName": "Sita Staff", "role": "Staff", "password": "Staff123!"},
    )
    assert inv_staff.status_code == 201
    staff_member_id = inv_staff.json()["id"]

    # Duplicate invite -> 409
    assert (
        client.post(
            f"/api/v1/organizations/{org_a}/members",
            headers=_auth_headers(token_a, org_a),
            json={"email": "staff@billcraft.in", "role": "Staff"},
        ).status_code
        == 409
    )

    # Update role and restore back to Staff
    role_upd = client.put(
        f"/api/v1/organizations/{org_a}/members/{staff_member_id}",
        headers=_auth_headers(token_a, org_a),
        json={"role": "Admin"},
    )
    assert role_upd.status_code == 200 and role_upd.json()["role"] == "Admin"
    client.put(
        f"/api/v1/organizations/{org_a}/members/{staff_member_id}",
        headers=_auth_headers(token_a, org_a),
        json={"role": "Staff"},
    )

    viewer_token = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@billcraft.in", "password": "Viewer123!"},
    ).json()["accessToken"]
    staff_token = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@billcraft.in", "password": "Staff123!"},
    ).json()["accessToken"]

    # Viewer cannot create customers/templates or change settings
    assert (
        client.post(
            "/api/v1/customers",
            headers=_auth_headers(viewer_token, org_a),
            json={"customerName": "Blocked", "phone": "9999999999"},
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/organizations/{org_a}/settings",
            headers=_auth_headers(viewer_token, org_a),
            json={"businessProfile": {"state": "Maharashtra"}},
        ).status_code
        == 403
    )
    # Viewer can read members list
    members_res = client.get(f"/api/v1/organizations/{org_a}/members", headers=_auth_headers(viewer_token, org_a))
    assert members_res.status_code == 200
    assert any(m["id"] == viewer_member_id for m in members_res.json()["items"])

    # Update Org A business profile & settings
    upd_settings = client.put(
        f"/api/v1/organizations/{org_a}/settings",
        headers=_auth_headers(token_a, org_a),
        json={
            "businessProfile": {
                "businessName": "Shree Enterprises Pvt Ltd",
                "gstin": "24AABCS1429B1ZS",
                "state": "Gujarat (24)",
                "address": "101 Ashram Road, Ahmedabad",
            },
            "settings": {"roundOffEnabled": True, "whatsappCountryCode": "91"},
        },
    )
    assert upd_settings.status_code == 200
    get_settings = client.get(f"/api/v1/organizations/{org_a}/settings", headers=_auth_headers(token_a, org_a))
    assert get_settings.status_code == 200
    assert get_settings.json()["businessProfile"]["gstin"] == "24AABCS1429B1ZS"
    assert len(get_settings.json()["auditLogs"]) >= 1

    # 4. Customers CRUD + Archive/Restore + History
    c1 = client.post(
        "/api/v1/customers",
        headers=_auth_headers(token_a, org_a),
        json={
            "customerName": "Rohan Mehta",
            "businessName": "Aarav Traders",
            "phone": "9876543210",
            "email": "rohan@aarav.in",
            "gstin": "24AAACR5055K1Z5",
            "billingAddress": "C.G. Road, Ahmedabad",
            "state": "Gujarat",
            "pincode": "380009",
        },
    )
    assert c1.status_code == 201
    cust_gj_id = c1.json()["id"]

    c2 = client.post(
        "/api/v1/customers",
        headers=_auth_headers(token_a, org_a),
        json={
            "customerName": "Priya Deshmukh",
            "businessName": "Sahyadri Imports",
            "phone": "9123456789",
            "state": "Maharashtra (27)",
        },
    )
    assert c2.status_code == 201
    cust_mh_id = c2.json()["id"]

    # Partial update, archive, restore
    assert (
        client.put(
            f"/api/v1/customers/{cust_mh_id}",
            headers=_auth_headers(token_a, org_a),
            json={"email": "priya@sahyadri.in"},
        ).json()["email"]
        == "priya@sahyadri.in"
    )
    assert client.delete(f"/api/v1/customers/{cust_mh_id}", headers=_auth_headers(token_a, org_a)).status_code == 200
    active_custs = client.get("/api/v1/customers", headers=_auth_headers(token_a, org_a)).json()["items"]
    assert all(c["id"] != cust_mh_id for c in active_custs)
    assert (
        client.put(
            f"/api/v1/customers/{cust_mh_id}",
            headers=_auth_headers(token_a, org_a),
            json={"isArchived": False},
        ).json()["isArchived"]
        is False
    )

    # 5. Products CRUD + Duplicate Code 409 + Categories
    p1 = client.post(
        "/api/v1/products",
        headers=_auth_headers(token_a, org_a),
        json={
            "productName": "Thermal Barcode Scanner",
            "productCode": "scan-01",
            "hsnSac": "8471",
            "unit": "Nos",
            "price": 1000,
            "gstRate": 18,
            "category": "Hardware",
        },
    )
    assert p1.status_code == 201
    prod_id = p1.json()["id"]
    assert p1.json()["productCode"] == "SCAN-01"

    # Duplicate product code -> 409
    assert (
        client.post(
            "/api/v1/products",
            headers=_auth_headers(token_a, org_a),
            json={"productName": "Dup", "productCode": "SCAN-01", "price": 500},
        ).status_code
        == 409
    )
    prods = client.get("/api/v1/products?category=Hardware&search=Barcode", headers=_auth_headers(token_a, org_a)).json()
    assert "Hardware" in prods["categories"]
    assert len(prods["items"]) == 1

    # 6. Templates CRUD, Schema Validation, Versioning, Duplicate, Delete vs Archive
    seeded_tpls = client.get("/api/v1/templates", headers=_auth_headers(token_a, org_a)).json()["items"]
    assert len(seeded_tpls) >= 1
    seeded_tpl_id = seeded_tpls[0]["id"]

    # Reject invalid schema: circular calculated fields
    bad_cycle = client.post(
        "/api/v1/templates",
        headers=_auth_headers(token_a, org_a),
        json={
            "name": "Bad Cycle",
            "documentType": "gst_invoice",
            "formFields": [
                {"fieldId": "f_a", "label": "A", "type": "calculated", "formula": "f_b + 1"},
                {"fieldId": "f_b", "label": "B", "type": "calculated", "formula": "f_a + 1"},
            ],
        },
    )
    assert bad_cycle.status_code == 400
    assert "Circular dependency" in bad_cycle.json()["detail"]

    # Reject invalid schema: duplicate fieldId
    bad_dup = client.post(
        "/api/v1/templates",
        headers=_auth_headers(token_a, org_a),
        json={
            "name": "Bad Dup",
            "documentType": "gst_invoice",
            "formFields": [
                {"fieldId": "po_num", "label": "PO 1", "type": "text"},
                {"fieldId": "po_num", "label": "PO 2", "type": "text"},
            ],
        },
    )
    assert bad_dup.status_code == 400

    # Create rich 2-page template with custom fields, formula, conditional rule, QR, barcode, repeating table
    custom_tpl_payload = {
        "name": "Enterprise 2-Page GST Invoice",
        "description": "Multi-page template with bindings and QR/Barcode",
        "documentType": "gst_invoice",
        "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
        "formFields": [
            {"fieldId": "po_number", "label": "PO Number", "type": "text", "required": True},
            {"fieldId": "handling_fee", "label": "Handling Fee", "type": "number", "defaultValue": "50"},
            {"fieldId": "total_with_fee", "label": "Total + Fee", "type": "calculated", "formula": "subtotal + handling_fee"},
            {"fieldId": "show_dispatch", "label": "Show Dispatch Note", "type": "checkbox", "defaultValue": False},
            {
                "fieldId": "dispatch_note",
                "label": "Dispatch Note",
                "type": "text",
                "visibilityRule": {"fieldId": "show_dispatch", "operator": "equals", "value": True},
            },
        ],
        "documentElements": [
            {"page": 1, "type": "company_logo", "x": 12, "y": 10, "width": 24, "height": 18},
            {"page": 1, "type": "custom_text", "x": 40, "y": 10, "width": 110, "height": 18, "content": "{{business_name}} — {{invoice_number}}\nBuyer: {{customer_name}} | PO: {{po_number}}"},
            {"page": 1, "type": "qr_code", "x": 165, "y": 10, "width": 26, "height": 26, "content": "upi://pay?pa=shree@upi&pn={{business_name}}&am={{grand_total}}"},
            {"page": 1, "type": "barcode", "x": 140, "y": 40, "width": 52, "height": 14, "content": "{{invoice_number}}"},
            {"page": 1, "type": "product_table", "x": 12, "y": 60, "width": 186, "height": 90},
            {"page": 1, "type": "custom_text", "x": 12, "y": 160, "width": 186, "height": 14, "content": "Total w/ Fee: {{total_with_fee}} | {{dispatch_note}}"},
            {"page": 2, "type": "custom_text", "x": 12, "y": 14, "width": 186, "height": 18, "content": "Page 2 Annexure — Delivery Schedule for {{invoice_number}}"},
            {
                "page": 2,
                "type": "repeating_table",
                "x": 12,
                "y": 38,
                "width": 186,
                "height": 60,
                "columns": ["Milestone", "Due", "Notes"],
                "sampleRows": [["Dispatch", "Day 1", "Packed"], ["Delivery", "Day 3", "Insured"]],
            },
            {"page": 2, "type": "signature", "x": 136, "y": 240, "width": 60, "height": 24, "content": "Authorized Signatory"},
        ],
        "bindings": [],
        "styling": {"primaryColor": "#0f766e", "fontFamily": "Inter, sans-serif"},
    }
    tpl_res = client.post("/api/v1/templates", headers=_auth_headers(token_a, org_a), json=custom_tpl_payload)
    assert tpl_res.status_code == 201, tpl_res.text
    tpl_id = tpl_res.json()["id"]
    assert tpl_res.json()["currentVersion"] == 1

    # Update template -> version 2
    tpl_v2 = client.put(
        f"/api/v1/templates/{tpl_id}",
        headers=_auth_headers(token_a, org_a),
        json={"description": "Updated v2 description"},
    )
    assert tpl_v2.status_code == 200
    assert tpl_v2.json()["currentVersion"] == 2
    vers = client.get(f"/api/v1/templates/{tpl_id}/versions", headers=_auth_headers(token_a, org_a)).json()["items"]
    assert [v["versionNumber"] for v in vers] == [2, 1]
    assert vers[0]["createdByName"] == "Aarav Patel"

    # Duplicate & delete unused copy
    dup_res = client.post(f"/api/v1/templates/{tpl_id}/duplicate", headers=_auth_headers(token_a, org_a))
    assert dup_res.status_code == 201
    dup_tpl_id = dup_res.json()["id"]
    assert "(Copy)" in dup_res.json()["name"]
    del_unused = client.delete(f"/api/v1/templates/{dup_tpl_id}", headers=_auth_headers(token_a, org_a))
    assert del_unused.status_code == 200 and del_unused.json()["deleted"] is True

    # 7. Tax Engine Calculation Verification (Intra-state vs Inter-state w/ state code normalization)
    tax_intra = client.post(
        "/api/v1/tax/calculate",
        headers=_auth_headers(token_a, org_a),
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat (24)",
            "documentDiscountAmount": 0,
            "items": [{"productId": prod_id, "name": "Scanner", "hsnSac": "8471", "quantity": 2, "unitPrice": 1000, "gstRate": 18}],
        },
    ).json()
    assert tax_intra["supplyType"] == "intra_state"
    assert tax_intra["cgstTotal"] == 180.0
    assert tax_intra["sgstTotal"] == 180.0
    assert tax_intra["igstTotal"] == 0.0
    assert tax_intra["grandTotal"] == 2360.0

    tax_inter = client.post(
        "/api/v1/tax/calculate",
        headers=_auth_headers(token_a, org_a),
        json={
            "isGst": True,
            "placeOfSupply": "Maharashtra (27)",
            "documentDiscountAmount": 100,
            "items": [{"name": "Scanner", "hsnSac": "8471", "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
        },
    ).json()
    assert tax_inter["supplyType"] == "inter_state"
    assert tax_inter["taxableTotal"] == 900.0
    assert tax_inter["igstTotal"] == 162.0
    assert tax_inter["grandTotal"] == 1062.0

    # 8. Draft Invoice Creation -> Edit -> Issue -> Immutable 409 -> Payments -> PDF & XSS check
    draft_res = client.post(
        "/api/v1/invoices",
        headers=_auth_headers(token_a, org_a),
        json={
            "customerId": cust_gj_id,
            "templateId": tpl_id,
            "placeOfSupply": "Gujarat",
            "customFields": {
                "po_number": "<script>alert('xss')</script>PO-101",
                "handling_fee": "50",
                "show_dispatch": False,
                "dispatch_note": "HIDDEN_NOTE",
            },
            "items": [{"productId": prod_id, "name": "Thermal Barcode Scanner", "hsnSac": "8471", "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
            "issueImmediately": False,
        },
    )
    assert draft_res.status_code == 201, draft_res.text
    inv_id = draft_res.json()["id"]
    assert draft_res.json()["status"] == "Draft"
    assert draft_res.json()["invoiceNumber"].startswith("DRAFT-")
    # Hidden conditional field cleared in snapshot
    assert draft_res.json()["snapshot"]["customFields"]["dispatch_note"] == ""
    # Calculated field resolved
    assert draft_res.json()["snapshot"]["customFields"]["total_with_fee"] == 1050.0

    # Update Draft invoice quantity 1 -> 2
    upd_draft = client.put(
        f"/api/v1/invoices/{inv_id}",
        headers=_auth_headers(token_a, org_a),
        json={
            "items": [{"productId": prod_id, "name": "Thermal Barcode Scanner", "hsnSac": "8471", "quantity": 2, "unitPrice": 1000, "gstRate": 18}],
            "customFields": {
                "po_number": "<script>alert('xss')</script>PO-202",
                "handling_fee": "50",
                "show_dispatch": False,
                "dispatch_note": "HIDDEN_NOTE",
            },
        },
    )
    assert upd_draft.status_code == 200
    assert upd_draft.json()["grandTotal"] == 2360.0

    # Issue Draft invoice -> gets sequential INV-2026-0001
    issue_res = client.post(f"/api/v1/invoices/{inv_id}/issue", headers=_auth_headers(token_a, org_a))
    assert issue_res.status_code == 200
    assert issue_res.json()["status"] == "Issued"
    assert issue_res.json()["invoiceNumber"] == "INV-2026-0001"

    # Attempt to mutate Issued invoice -> 409 immutable
    imm_res = client.put(
        f"/api/v1/invoices/{inv_id}",
        headers=_auth_headers(token_a, org_a),
        json={"notes": "Tamper"},
    )
    assert imm_res.status_code == 409

    # Verify deleting an in-use template archives instead of deleting
    del_used = client.delete(f"/api/v1/templates/{tpl_id}", headers=_auth_headers(token_a, org_a))
    assert del_used.status_code == 200
    assert del_used.json()["archived"] is True

    # Record partial & full payments
    pay1 = client.post(f"/api/v1/invoices/{inv_id}/payments", headers=_auth_headers(token_a, org_a), json={"amount": 1000})
    assert pay1.status_code == 200 and pay1.json()["status"] == "Partially Paid"
    pay2 = client.post(f"/api/v1/invoices/{inv_id}/payments", headers=_auth_headers(token_a, org_a), json={"amount": 1360})
    assert pay2.status_code == 200 and pay2.json()["status"] == "Paid"

    # 9. Verify XSS escaping in HTML + Real Playwright Multi-Page PDF Generation + Storage
    inv_detail = client.get(f"/api/v1/invoices/{inv_id}", headers=_auth_headers(token_a, org_a)).json()
    rendered_html = render_document_html(
        document_number=inv_detail["invoiceNumber"],
        paper_config=inv_detail["templateVersion"]["paperConfig"],
        document_elements=inv_detail["templateVersion"]["documentElements"],
        snapshot=inv_detail["snapshot"],
        form_fields=inv_detail["templateVersion"]["formFields"],
        bindings=inv_detail["templateVersion"]["bindings"],
        styling=inv_detail["templateVersion"]["styling"],
    )
    assert "<script>" not in rendered_html
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;PO-202" in rendered_html
    assert "HIDDEN_NOTE" not in rendered_html
    assert "2050" in rendered_html  # calculated subtotal (2000) + handling_fee (50)
    assert rendered_html.count('<section class="page"') == 2

    gen_res = client.post(f"/api/v1/documents/{inv_id}/generate", headers=_auth_headers(token_a, org_a), json={"kind": "invoice"})
    assert gen_res.status_code == 201, gen_res.text
    assert gen_res.json()["fileName"] == "INV-2026-0001.pdf"
    assert gen_res.json()["sizeBytes"] > 5000

    dl_res = client.get(f"/api/v1/documents/{inv_id}/download?kind=invoice", headers=_auth_headers(token_a, org_a))
    assert dl_res.status_code == 200
    assert dl_res.headers["content-type"] == "application/pdf"
    pdf_bytes = dl_res.content
    assert pdf_bytes.startswith(b"%PDF-1.")
    # Count PDF page objects (/Type /Page followed by non-'s') -> must be 2 pages!
    page_count = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf_bytes))
    assert page_count == 2

    share_res = client.post(f"/api/v1/documents/{inv_id}/share", headers=_auth_headers(token_a, org_a), json={"kind": "invoice"})
    assert share_res.status_code == 200
    assert share_res.json()["recipientPhone"] == "919876543210"
    assert "https://wa.me/919876543210" in share_res.json()["whatsappUrl"]

    # 10. Quotations CRUD, Conversion to Issued Invoice, and Historical Immutability
    quo_res = client.post(
        "/api/v1/quotations",
        headers=_auth_headers(staff_token, org_a),
        json={
            "customerId": cust_mh_id,
            "templateId": seeded_tpl_id,
            "placeOfSupply": "Maharashtra (27)",
            "items": [{"productId": prod_id, "name": "Thermal Barcode Scanner", "hsnSac": "8471", "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
            "notes": "Valid for 15 days",
        },
    )
    assert quo_res.status_code == 201, quo_res.text
    quo_id = quo_res.json()["id"]
    assert quo_res.json()["quotationNumber"] == "QUO-2026-0001"
    assert quo_res.json()["grandTotal"] == 1180.0

    # Cannot convert Draft quotation
    assert client.post(f"/api/v1/quotations/{quo_id}/convert", headers=_auth_headers(staff_token, org_a)).status_code == 409

    # Accept quotation and convert
    assert client.post(f"/api/v1/quotations/{quo_id}/issue", headers=_auth_headers(staff_token, org_a), json={"status": "Accepted"}).status_code == 200
    conv_res = client.post(f"/api/v1/quotations/{quo_id}/convert", headers=_auth_headers(staff_token, org_a))
    assert conv_res.status_code == 201
    conv_inv_id = conv_res.json()["invoiceId"]
    assert conv_res.json()["invoiceNumber"] == "INV-2026-0002"
    assert conv_res.json()["sourceQuotationId"] == quo_id

    # Duplicate convert -> 409
    assert client.post(f"/api/v1/quotations/{quo_id}/convert", headers=_auth_headers(staff_token, org_a)).status_code == 409

    # Verify child invoice_items & invoice_tax_breakdowns rows exist in PostgreSQL
    with pg_engine.connect() as conn:
        item_count = conn.execute(text("SELECT count(*) FROM invoice_items WHERE invoice_id = :id"), {"id": conv_inv_id}).scalar()
        tb_count = conn.execute(text("SELECT count(*) FROM invoice_tax_breakdowns WHERE invoice_id = :id"), {"id": conv_inv_id}).scalar()
        assert item_count == 1
        assert tb_count == 1

    # Staff cannot cancel invoice (403); Owner can (200); duplicate cancel -> 409
    assert client.post(f"/api/v1/invoices/{conv_inv_id}/cancel", headers=_auth_headers(staff_token, org_a)).status_code == 403
    assert client.post(f"/api/v1/invoices/{conv_inv_id}/cancel", headers=_auth_headers(token_a, org_a)).status_code == 200
    assert client.post(f"/api/v1/invoices/{conv_inv_id}/cancel", headers=_auth_headers(token_a, org_a)).status_code == 409

    # Historical invoice snapshot/templateVersion remains v2 even if seeded template is updated to v2
    client.put(
        f"/api/v1/templates/{seeded_tpl_id}",
        headers=_auth_headers(token_a, org_a),
        json={"description": "Later edit should not mutate historical issued invoices"},
    )
    conv_detail = client.get(f"/api/v1/invoices/{conv_inv_id}", headers=_auth_headers(token_a, org_a)).json()
    assert conv_detail["snapshot"]["meta"]["convertedFromQuotation"] == "QUO-2026-0001"

    # 11. History, Dashboard, Analytics & Global Search
    cust_docs = client.get(f"/api/v1/customers/{cust_gj_id}/documents", headers=_auth_headers(token_a, org_a)).json()
    assert len(cust_docs["invoices"]) == 1

    hist = client.get("/api/v1/history?type=all&search=INV-2026", headers=_auth_headers(token_a, org_a)).json()
    assert len(hist["items"]) == 2

    dash = client.get("/api/v1/reports/dashboard", headers=_auth_headers(token_a, org_a)).json()
    assert dash["stats"]["totalInvoices"] == 2
    assert dash["stats"]["totalRevenue"] == 2360.0  # cancelled INV-0002 excluded
    assert dash["stats"]["pendingPayments"] == 0.0
    assert dash["stats"]["totalQuotations"] == 1
    assert dash["stats"]["totalCustomers"] == 2
    assert dash["stats"]["totalProducts"] == 1
    assert len(dash["recentInvoices"]) == 2
    assert len(dash["recentActivities"]) >= 1

    analytics = client.get("/api/v1/reports/analytics", headers=_auth_headers(token_a, org_a)).json()
    assert len(analytics["gstSummary"]) == 1
    assert analytics["gstSummary"][0]["hsnSac"] == "8471"
    assert analytics["topCustomers"][0]["customerName"] == "Aarav Traders"
    assert analytics["topProducts"][0]["productName"] == "Thermal Barcode Scanner"

    search = client.get("/api/v1/search?q=Scanner", headers=_auth_headers(token_a, org_a)).json()
    assert any(r["type"] == "product" for r in search["results"])
