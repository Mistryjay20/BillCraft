"""PostgreSQL-backed Phase 4 integration test suite for the Document Template Designer."""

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

    old_url = db_mod.settings.DATABASE_URL
    db_mod.settings.DATABASE_URL = TEST_DB_URL
    try:
        command.upgrade(alembic_cfg, "head")
    finally:
        db_mod.settings.DATABASE_URL = old_url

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


def _auth(token: str, org_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id:
        headers["X-Organization-Id"] = org_id
    return headers


def _register(client: TestClient, email: str, full_name: str, org_name: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password@123", "fullName": full_name, "organizationName": org_name},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return body["accessToken"], body["organizations"][0]["id"]


def _login(client: TestClient, email: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "Password@123"})
    assert res.status_code == 200, res.text
    return res.json()["accessToken"]


def _sample_designer_elements():
    return [
        {
            "id": "el_biz",
            "type": "heading",
            "label": "Legal Header",
            "page": 1,
            "x": 10,
            "y": 10,
            "width": 120,
            "height": 12,
            "bindingKey": "business_legal_name",
            "content": "{{business_legal_name}} | PAN: {{business_pan}}",
            "style": {
                "fontFamily": "DM Sans",
                "fontSize": 13,
                "fontWeight": "700",
                "color": "#111827",
                "backgroundColor": "transparent",
                "borderColor": "#2563EB",
                "borderWidth": 1.5,
                "borderRadius": 2,
                "padding": 2,
                "margin": 1,
                "align": "left",
            },
            "visible": True,
            "locked": False,
        },
        {
            "id": "el_div",
            "type": "divider",
            "label": "Dashed Rule",
            "page": 1,
            "x": 10,
            "y": 26,
            "width": 180,
            "height": 1,
            "content": "",
            "style": {"strokeColor": "#64748B", "strokeWidth": 1.5, "strokeStyle": "dashed"},
            "visible": True,
        },
        {
            "id": "el_pay",
            "type": "payment_details",
            "label": "Payment Summary",
            "page": 1,
            "x": 10,
            "y": 30,
            "width": 140,
            "height": 12,
            "bindingKey": "payment_details",
            "content": "{{payment_details}} | Bank: {{business_bank_details}}",
            "style": {"fontSize": 9, "color": "#334155"},
            "visible": True,
        },
        {
            "id": "el_tbl",
            "type": "product_table",
            "label": "Items Table",
            "page": 1,
            "x": 10,
            "y": 48,
            "width": 185,
            "height": 70,
            "bindingKey": "items_table",
            "content": "{{items_table}}",
            "style": {
                "headerBg": "#111827",
                "headerColor": "#FFFFFF",
                "borderColor": "#CBD5E1",
                "fontFamily": "JetBrains Mono",
                "fontSize": 8.5,
                "showHsn": False,
                "showTax": True,
                "showDiscount": True,
                "showUnit": True,
            },
            "visible": True,
        },
        {
            "id": "el_qr",
            "type": "qr_code",
            "label": "UPI QR",
            "page": 1,
            "x": 155,
            "y": 128,
            "width": 25,
            "height": 25,
            "bindingKey": "qr_payload",
            "content": "{{qr_payload}}",
            "style": {"padding": 1, "borderWidth": 1, "borderColor": "#CBD5E1"},
            "visible": True,
        },
        {
            "id": "el_bc",
            "type": "barcode",
            "label": "Doc Barcode",
            "page": 1,
            "x": 10,
            "y": 130,
            "width": 55,
            "height": 14,
            "bindingKey": "barcode_value",
            "content": "{{barcode_value}}",
            "style": {},
            "visible": True,
        },
        {
            "id": "el_sig",
            "type": "signature",
            "label": "Authorized Signatory",
            "page": 1,
            "x": 135,
            "y": 160,
            "width": 55,
            "height": 16,
            "content": "{{authorized_signatory_name}}\n{{authorized_signatory_designation}}",
            "style": {"fontSize": 8.5, "fontWeight": "600"},
            "visible": True,
        },
    ]


def test_phase4_template_lifecycle_version_restore_and_safe_delete(client: TestClient):
    token, org_id = _register(client, "owner_p4@example.com", "Owner P4", "Apex Fabrics")
    hdrs = _auth(token, org_id)

    # Create template v1
    created = client.post(
        "/api/v1/templates",
        headers=hdrs,
        json={
            "name": "Designer Pro A4",
            "description": "Custom Phase 4 layout",
            "documentType": "gst_invoice",
            "paperConfig": {
                "size": "A4",
                "widthMm": 210,
                "heightMm": 297,
                "marginTopMm": 8,
                "marginRightMm": 8,
                "marginBottomMm": 8,
                "marginLeftMm": 8,
            },
            "formFields": [],
            "documentElements": _sample_designer_elements(),
            "bindings": [],
            "styling": {"accentColor": "#2563EB", "fontFamily": "DM Sans", "showGrid": True},
        },
    )
    assert created.status_code == 201, created.text
    tpl = created.json()
    tpl_id = tpl["id"]
    assert tpl["currentVersion"] == 1
    assert tpl["paperSize"] == "A4"
    assert tpl["documentElements"][0]["style"]["fontFamily"] == "DM Sans"
    assert tpl["documentElements"][1]["style"]["strokeStyle"] == "dashed"
    assert tpl["documentElements"][3]["style"]["showDiscount"] is True
    assert tpl["documentElements"][3]["style"]["showHsn"] is False

    # Update template -> creates v2
    updated = client.put(
        f"/api/v1/templates/{tpl_id}",
        headers=hdrs,
        json={
            "name": "Designer Pro A4 Edited",
            "description": "Updated heading copy",
            "documentType": "gst_invoice",
            "paperConfig": tpl["paperConfig"],
            "formFields": [],
            "documentElements": [
                {
                    **tpl["documentElements"][0],
                    "content": "UPDATED V2 TITLE",
                },
                *tpl["documentElements"][1:],
            ],
            "bindings": [],
            "styling": tpl["styling"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["currentVersion"] == 2
    assert updated.json()["documentElements"][0]["content"] == "UPDATED V2 TITLE"

    # Restore version v1 -> creates v3 matching v1
    restored_v = client.post(f"/api/v1/templates/{tpl_id}/versions/1/restore", headers=hdrs)
    assert restored_v.status_code == 200, restored_v.text
    assert restored_v.json()["currentVersion"] == 3
    assert restored_v.json()["documentElements"][0]["content"] == "{{business_legal_name}} | PAN: {{business_pan}}"

    # Version history now lists v3, v2, v1
    versions = client.get(f"/api/v1/templates/{tpl_id}/versions", headers=hdrs)
    assert versions.status_code == 200
    assert [v["versionNumber"] for v in versions.json()["items"]] == [3, 2, 1]

    # Duplicate template
    dup = client.post(f"/api/v1/templates/{tpl_id}/duplicate", headers=hdrs)
    assert dup.status_code == 201
    dup_id = dup.json()["id"]
    assert dup.json()["name"].endswith("(Copy)")

    # Archive & restore unreferenced duplicate, then permanently delete it
    arch = client.put(f"/api/v1/templates/{dup_id}", headers=hdrs, json={"archive": True})
    assert arch.status_code == 200 and arch.json()["isArchived"] is True

    active_list = client.get("/api/v1/templates", headers=hdrs).json()["items"]
    assert all(t["id"] != dup_id for t in active_list)
    all_list = client.get("/api/v1/templates?includeArchived=true", headers=hdrs).json()["items"]
    assert any(t["id"] == dup_id for t in all_list)

    unarch = client.put(f"/api/v1/templates/{dup_id}", headers=hdrs, json={"archive": False})
    assert unarch.status_code == 200 and unarch.json()["isArchived"] is False

    hard_del = client.delete(f"/api/v1/templates/{dup_id}", headers=hdrs)
    assert hard_del.status_code == 200
    assert hard_del.json()["deleted"] is True

    # Link tpl_id to an invoice, then verify DELETE safely archives instead of destroying history
    cust_res = client.post(
        "/api/v1/customers",
        headers=hdrs,
        json={"customerName": "SafeDel Customer", "phone": "+91 98250 11223", "state": "Gujarat"},
    )
    assert cust_res.status_code == 201, cust_res.text
    cust = cust_res.json()
    inv = client.post(
        "/api/v1/invoices",
        headers=hdrs,
        json={
            "customerId": cust["id"],
            "templateId": tpl_id,
            "issueDate": "2026-11-12",
            "dueDate": "2026-11-27",
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "items": [{"name": "Fabric Roll", "quantity": 2, "unitPrice": 1500, "gstRate": 5}],
        },
    )
    assert inv.status_code == 201, inv.text

    safe_del = client.delete(f"/api/v1/templates/{tpl_id}", headers=hdrs)
    assert safe_del.status_code == 200
    assert safe_del.json()["archived"] is True
    assert client.get(f"/api/v1/templates/{tpl_id}", headers=hdrs).json()["isArchived"] is True


def test_phase4_rbac_org_isolation_and_schema_validation(client: TestClient):
    owner_token, org_a = _register(client, "owner_sec_p4@example.com", "Owner A", "Org A Studio")
    hdrs_a = _auth(owner_token, org_a)

    # Invite Viewer & Staff to Org A
    assert client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=hdrs_a,
        json={"email": "viewer_p4@example.com", "fullName": "Viewer P4", "role": "Viewer", "password": "Password@123"},
    ).status_code == 201
    assert client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=hdrs_a,
        json={"email": "staff_p4@example.com", "fullName": "Staff P4", "role": "Staff", "password": "Password@123"},
    ).status_code == 201

    viewer_hdrs = _auth(_login(client, "viewer_p4@example.com"), org_a)
    staff_hdrs = _auth(_login(client, "staff_p4@example.com"), org_a)

    tpl_list = client.get("/api/v1/templates", headers=viewer_hdrs)
    assert tpl_list.status_code == 200
    base_tpl = tpl_list.json()["items"][0]
    base_id = base_tpl["id"]

    # Viewer cannot create, update, duplicate, or restore
    assert client.post("/api/v1/templates", headers=viewer_hdrs, json={"name": "Nope"}).status_code == 403
    assert client.put(f"/api/v1/templates/{base_id}", headers=viewer_hdrs, json={"name": "Nope"}).status_code == 403
    assert client.post(f"/api/v1/templates/{base_id}/duplicate", headers=viewer_hdrs).status_code == 403
    assert client.post(f"/api/v1/templates/{base_id}/versions/1/restore", headers=viewer_hdrs).status_code == 403

    # Staff can duplicate, cannot delete (Owner/Admin only)
    staff_dup = client.post(f"/api/v1/templates/{base_id}/duplicate", headers=staff_hdrs)
    assert staff_dup.status_code == 201
    assert client.delete(f"/api/v1/templates/{staff_dup.json()['id']}", headers=staff_hdrs).status_code == 403

    # Cross-org isolation
    other_token, org_b = _register(client, "owner_b_p4@example.com", "Owner B", "Org B")
    hdrs_b = _auth(other_token, org_b)
    assert client.get(f"/api/v1/templates/{base_id}", headers=hdrs_b).status_code in (403, 404)
    assert client.put(f"/api/v1/templates/{base_id}", headers=hdrs_b, json={"name": "Hijack"}).status_code in (403, 404)

    # Validation rejections (invalid doc type, paper dims, negative element width, XSS script injection)
    bad_type = client.post(
        "/api/v1/templates",
        headers=hdrs_a,
        json={"name": "Bad DocType", "documentType": "invalid_doc"},
    )
    assert bad_type.status_code == 400

    bad_paper = client.post(
        "/api/v1/templates",
        headers=hdrs_a,
        json={"name": "Tiny Paper", "documentType": "gst_invoice", "paperConfig": {"size": "CUSTOM", "widthMm": 10, "heightMm": 20}},
    )
    assert bad_paper.status_code == 400

    bad_el = client.post(
        "/api/v1/templates",
        headers=hdrs_a,
        json={
            "name": "Zero Width El",
            "documentType": "gst_invoice",
            "documentElements": [{"id": "e1", "type": "heading", "x": 10, "y": 10, "width": 0, "height": 10, "content": "Hi"}],
        },
    )
    assert bad_el.status_code == 400

    xss_el = client.post(
        "/api/v1/templates",
        headers=hdrs_a,
        json={
            "name": "XSS El",
            "documentType": "gst_invoice",
            "documentElements": [
                {"id": "e1", "type": "custom_text", "x": 10, "y": 10, "width": 50, "height": 10, "content": "<script>alert(1)</script>"}
            ],
        },
    )
    assert xss_el.status_code == 400


def test_phase4_html_parity_and_playwright_multi_size_pdf_rendering(client: TestClient):
    token, org_id = _register(client, "owner_pdf_p4@example.com", "Owner PDF", "Surya Precision")
    hdrs = _auth(token, org_id)

    # Update Business Profile with PAN, Bank, UPI, and Signatory details
    prof = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={
            "legalName": "Surya Precision Engineering Pvt Ltd",
            "tradeName": "Surya Precision",
            "gstin": "24AABCS1429B1Z5",
            "pan": "AABCS1429B",
            "state": "Gujarat",
            "stateCode": "24",
            "upiId": "surya@okicici",
            "bankDetails": "ICICI Bank A/C 000999888777",
            "authorizedSignatoryName": "Vikram Desai",
            "authorizedSignatoryDesignation": "Director",
        },
    )
    assert prof.status_code == 200, prof.text

    elements = _sample_designer_elements()
    # Add page 2 element for multi-page PDF check
    elements_2page = [
        *elements,
        {
            "id": "el_p2_terms",
            "type": "terms_and_conditions",
            "label": "Page 2 Terms",
            "page": 2,
            "x": 10,
            "y": 15,
            "width": 170,
            "height": 20,
            "content": "Page 2 Annexure Terms: {{terms_and_conditions}}",
            "style": {"fontSize": 9, "color": "#475569"},
            "visible": True,
        },
    ]

    # 1. HTML preview verification (tokens, SVG QR/barcode, dashed rule, transparent border, columns)
    html_res = client.post(
        "/api/v1/templates/preview-html",
        headers=hdrs,
        json={
            "name": "Parity Check Template",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297, "marginTopMm": 8, "marginRightMm": 8, "marginBottomMm": 8, "marginLeftMm": 8},
            "formFields": [],
            "documentElements": elements_2page,
            "bindings": [],
            "styling": {"fontFamily": "DM Sans"},
        },
    )
    assert html_res.status_code == 200, html_res.text
    html = html_res.json()["html"]
    assert "Surya Precision Engineering Pvt Ltd" in html
    assert "AABCS1429B" in html
    assert "ICICI Bank A/C 000999888777" in html
    assert "surya@okicici" in html
    assert "Vikram Desai" in html
    assert "dashed" in html
    assert "solid #2563EB;" in html
    assert "<svg" in html
    # Product table column toggles honored (showHsn=False, showDiscount=True)
    assert ">Disc%</th>" in html
    assert ">HSN</th>" not in html
    assert "Page 2 Annexure Terms" in html

    # 2. Playwright PDF preview across A4 (2 pages), Thermal 58mm, Thermal 80mm, and Custom mm
    a4_pdf = client.post(
        "/api/v1/templates/preview-pdf",
        headers=hdrs,
        json={
            "name": "A4 2-Page PDF",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297, "marginTopMm": 8, "marginRightMm": 8, "marginBottomMm": 8, "marginLeftMm": 8},
            "formFields": [],
            "documentElements": elements_2page,
            "bindings": [],
            "styling": {"fontFamily": "DM Sans"},
        },
    )
    assert a4_pdf.status_code == 200, a4_pdf.text
    assert a4_pdf.headers["content-type"] == "application/pdf"
    assert a4_pdf.content.startswith(b"%PDF-")
    assert b"%%EOF" in a4_pdf.content[-128:]
    # Confirm multi-page PDF produced 2 pages
    page_objs = re.findall(rb"/Type\s*/Page\b", a4_pdf.content)
    assert len(page_objs) == 2

    for size_name, dims in [
        ("THERMAL_58", {"size": "THERMAL_58", "widthMm": 58, "heightMm": 160, "marginTopMm": 2, "marginRightMm": 2, "marginBottomMm": 2, "marginLeftMm": 2}),
        ("THERMAL_80", {"size": "THERMAL_80", "widthMm": 80, "heightMm": 200, "marginTopMm": 3, "marginRightMm": 3, "marginBottomMm": 3, "marginLeftMm": 3}),
        ("CUSTOM", {"size": "CUSTOM", "widthMm": 120, "heightMm": 180, "marginTopMm": 5, "marginRightMm": 5, "marginBottomMm": 5, "marginLeftMm": 5}),
    ]:
        pdf_resp = client.post(
            "/api/v1/templates/preview-pdf",
            headers=hdrs,
            json={
                "name": f"Test {size_name}",
                "documentType": "retail_bill",
                "paperConfig": dims,
                "formFields": [],
                "documentElements": [
                    {"id": "t1", "type": "heading", "x": 4, "y": 5, "width": dims["widthMm"] - 8, "height": 8, "content": "{{business_name}}", "style": {"fontSize": 10, "fontWeight": "700"}},
                    {"id": "t2", "type": "product_table", "x": 4, "y": 18, "width": dims["widthMm"] - 8, "height": 45, "content": "{{items_table}}", "style": {"headerBg": "#111827", "headerColor": "#FFFFFF", "fontSize": 7.5}},
                ],
                "bindings": [],
                "styling": {},
            },
        )
        assert pdf_resp.status_code == 200, pdf_resp.text
        assert pdf_resp.content.startswith(b"%PDF-")
