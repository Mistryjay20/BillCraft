"""PostgreSQL-backed Phase 5 integration test suite for the Dynamic Form Builder, Logic, Attachments & PDF Engine."""

import base64
import os
from pathlib import Path
import struct
import zlib

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core import database as db_mod
from app.core.config import Settings
from app.core.database import get_db
from app.document_engine.schema_engine import (
    evaluate_all_calculated_fields,
    evaluate_safe_formula,
    evaluate_visibility_rule,
    resolve_bound_custom_values,
    resolve_dependent_options,
    validate_template_schema,
)
from app.main import app
from app.services import document_service
from app.storage.driver import LocalStorageDriver

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://billcraft:billcraft@127.0.0.1:5432/billcraft_test",
)
BACKEND_DIR = Path(__file__).resolve().parents[2]


def _make_valid_png_bytes() -> bytes:
    """Generates a minimal 2x2 valid RGBA PNG image dynamically using stdlib zlib."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0)
    raw_scanlines = b"\x00\x00\x00\x00\xff\x00\x00\x00\xff\x00\x00\x00\x00\xff\x00\x00\x00\xff"
    idat = zlib.compress(raw_scanlines)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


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
    storage_dir = tmp_path / "billcraft-phase5"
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


def test_decimal_safe_formulas_and_chaining():
    assert evaluate_safe_formula("0.1 + 0.2", {}) == 0.3
    assert evaluate_safe_formula("19.99 * 1.18", {}) == 23.59
    assert evaluate_safe_formula("100 / zero_val", {"zero_val": 0}) == 0

    fields = [
        {"id": "f1", "fieldId": "freight", "type": "number"},
        {"id": "f2", "fieldId": "insurance", "type": "calculated", "formula": "freight * 0.1"},
        {"id": "f3", "fieldId": "total_charges", "type": "calculated", "formula": "freight + insurance"},
    ]
    res = evaluate_all_calculated_fields(fields, {"freight": 200}, {"subtotal": 1000})
    assert res["errorsByFieldId"] == {}
    assert res["calculatedValues"]["insurance"] == 20
    assert res["calculatedValues"]["total_charges"] == 220


def test_compound_visibility_and_dependent_options():
    rule_and = {
        "action": "show",
        "logicMode": "and",
        "conditions": [
            {"fieldId": "dispatch_mode", "operator": "equals", "value": "Courier"},
            {"fieldId": "insured", "operator": "checked"},
        ],
    }
    assert evaluate_visibility_rule(rule_and, {"dispatch_mode": "Courier", "insured": True}) is True
    assert evaluate_visibility_rule(rule_and, {"dispatch_mode": "Courier", "insured": False}) is False

    rule_hide_or = {
        "action": "hide",
        "logicMode": "or",
        "conditions": [
            {"fieldId": "status", "operator": "in", "value": "Exempt, Internal"},
            {"fieldId": "amount", "operator": "less_than", "value": 10},
        ],
    }
    assert evaluate_visibility_rule(rule_hide_or, {"status": "Exempt", "amount": 500}) is False
    assert evaluate_visibility_rule(rule_hide_or, {"status": "Standard", "amount": 500}) is True

    dep_field = {
        "fieldId": "city",
        "type": "dropdown",
        "options": ["Other"],
        "dependentOptions": {
            "parentFieldId": "state",
            "map": {"Gujarat": ["Surat", "Ahmedabad"], "Maharashtra": ["Mumbai", "Pune"]},
        },
    }
    assert resolve_dependent_options(dep_field, {"state": "Gujarat"}) == ["Surat", "Ahmedabad"]
    assert resolve_dependent_options(dep_field, {"state": "Unknown"}) == ["Other"]


def test_schema_validation_rejects_cycles_unknown_targets_and_xss():
    bad_schema = validate_template_schema(
        {
            "documentType": "gst_invoice",
            "formFields": [
                {"id": "1", "fieldId": "dup_id", "type": "text", "label": "A"},
                {"id": "2", "fieldId": "dup_id", "type": "text", "label": "B"},
                {"id": "3", "fieldId": "bad<id", "type": "text", "label": "<script>alert(1)</script>"},
                {
                    "id": "4",
                    "fieldId": "qty",
                    "type": "number",
                    "label": "Qty",
                    "validation": {"min": 20, "max": 5},
                },
                {"id": "5", "fieldId": "calc_a", "type": "calculated", "label": "Calc A", "formula": "calc_b + 1"},
                {"id": "6", "fieldId": "calc_b", "type": "calculated", "label": "Calc B", "formula": "calc_a + 1"},
                {
                    "id": "7",
                    "fieldId": "cond_a",
                    "type": "text",
                    "label": "Cond A",
                    "visibilityRule": {"action": "show", "logicMode": "and", "conditions": [{"fieldId": "cond_b", "operator": "not_empty"}]},
                },
                {
                    "id": "8",
                    "fieldId": "cond_b",
                    "type": "text",
                    "label": "Cond B",
                    "visibilityRule": {"action": "show", "logicMode": "and", "conditions": [{"fieldId": "cond_a", "operator": "not_empty"}]},
                },
                {
                    "id": "9",
                    "fieldId": "cond_missing",
                    "type": "text",
                    "label": "Missing Target",
                    "visibilityRule": {"fieldId": "does_not_exist", "operator": "equals", "value": "1"},
                },
                {
                    "id": "10",
                    "fieldId": "rep_bad",
                    "type": "repeating_section",
                    "label": "Rep",
                    "minItems": 5,
                    "maxItems": 2,
                    "itemFields": [{"fieldId": "x", "type": "text"}],
                },
            ],
            "documentElements": [],
            "bindings": [],
        }
    )
    assert bad_schema["valid"] is False
    joined = " | ".join(bad_schema["errors"])
    assert "Duplicate fieldId" in joined
    assert "Invalid fieldId" in joined
    assert "Unsafe HTML/script" in joined
    assert "min cannot exceed max" in joined
    assert "Circular dependency detected in calculated fields" in joined
    assert "Circular dependency detected in conditional visibility rules" in joined
    assert "unknown fieldId" in joined
    assert "minItems cannot exceed maxItems" in joined


def test_file_uploads_rbac_magic_bytes_and_cross_org_isolation(client: TestClient):
    token_a, org_a = _register(client, "p5files_a@example.com", "Owner A", "Org A")
    token_b, org_b = _register(client, "p5files_b@example.com", "Owner B", "Org B")

    # Add Viewer to Org A
    viewer_res = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth(token_a, org_a),
        json={"email": "viewer_p5@example.com", "fullName": "Viewer User", "password": "Password@123", "role": "Viewer"},
    )
    assert viewer_res.status_code == 201, viewer_res.text
    viewer_login = client.post("/api/v1/auth/login", json={"email": "viewer_p5@example.com", "password": "Password@123"})
    viewer_token = viewer_login.json()["accessToken"]

    png_bytes = _make_valid_png_bytes()

    # Viewer cannot upload files
    r_viewer = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=_auth(viewer_token, org_a),
        files={"file": ("doc.png", png_bytes, "image/png")},
    )
    assert r_viewer.status_code == 403

    # Spoofed magic bytes rejected
    r_spoof = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=_auth(token_a, org_a),
        files={"file": ("fake.png", b"<script>alert(1)</script>", "image/png")},
    )
    assert r_spoof.status_code == 400

    # Valid PNG upload succeeds
    r_up = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=_auth(token_a, org_a),
        files={"file": ("packing_slip.png", png_bytes, "image/png")},
    )
    assert r_up.status_code == 201, r_up.text
    uploaded = r_up.json()
    assert uploaded["fileId"]
    assert uploaded["url"] == f"/api/v1/files/{uploaded['fileId']}"

    # Signature data URL upload succeeds
    b64_png = base64.b64encode(png_bytes).decode("ascii")
    r_sig = client.post(
        "/api/v1/files/signature",
        headers=_auth(token_a, org_a),
        json={"dataUrl": f"data:image/png;base64,{b64_png}", "fileName": "client_sign.png"},
    )
    assert r_sig.status_code == 201, r_sig.text
    sig_ref = r_sig.json()
    assert sig_ref["purpose"] == "signature"

    # Org A can download file; Org B receives 404
    r_get_a = client.get(uploaded["url"], headers=_auth(token_a, org_a))
    assert r_get_a.status_code == 200
    assert r_get_a.content == png_bytes

    r_get_b = client.get(uploaded["url"], headers=_auth(token_b, org_b))
    assert r_get_b.status_code == 404


def test_full_phase5_template_invoice_quotation_validation_selectors_and_pdf(client: TestClient):
    token, org_id = _register(client, "p5e2e@example.com", "Meera Shah", "Kiran Industries")
    headers = _auth(token, org_id)

    cust_res = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "customerName": "Ananya Desai",
            "businessName": "Desai Logistics Pvt Ltd",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "+91 98200 11223",
            "email": "accounts@desailogistics.in",
            "gstin": "27AAACD1234A1Z5",
            "state": "Maharashtra",
            "pincode": "400001",
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    cust = cust_res.json()
    cust_id = cust["id"]
    cust_label = cust["businessName"] or cust["customerName"]

    prod_res = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "itemType": "product",
            "productName": "Industrial Pallet Crate",
            "productCode": "SKU-PAL-01",
            "hsnSac": "9401",
            "unit": "Nos",
            "price": 500,
            "gstRate": 18,
        },
    )
    assert prod_res.status_code == 201, prod_res.text
    prod = prod_res.json()
    prod_id = prod["id"]
    prod_label = prod["productName"]

    # Upload signature image for invoice
    b64_png = base64.b64encode(_make_valid_png_bytes()).decode("ascii")
    sig_ref = client.post(
        "/api/v1/files/signature",
        headers=headers,
        json={"dataUrl": f"data:image/png;base64,{b64_png}", "fileName": "buyer_sig.png"},
    ).json()

    # Build Phase 5 rich template with nested conditional section, repeating section, selectors, calculated field, and signature
    form_fields = [
        {"id": "f_po", "fieldId": "po_number", "type": "text", "label": "PO Number", "required": True, "colSpan": 6},
        {"id": "f_email", "fieldId": "contact_email", "type": "email", "label": "Dispatch Email", "required": False, "colSpan": 6},
        {"id": "f_add_freight", "fieldId": "add_freight", "type": "checkbox", "label": "Add Freight", "defaultValue": False, "colSpan": 6},
        {
            "id": "f_cond_sec",
            "fieldId": "freight_section",
            "type": "conditional_section",
            "label": "Freight Details",
            "colSpan": 12,
            "visibilityRule": {"action": "show", "logicMode": "and", "conditions": [{"fieldId": "add_freight", "operator": "checked"}]},
            "children": [
                {"id": "f_famt", "fieldId": "freight_charge", "type": "number", "label": "Freight Charge", "required": True, "colSpan": 6, "validation": {"min": 1}},
                {"id": "f_ftax", "fieldId": "freight_with_gst", "type": "calculated", "label": "Freight + 18% GST", "formula": "freight_charge * 1.18", "colSpan": 6},
            ],
        },
        {"id": "f_ref_cust", "fieldId": "broker_customer", "type": "customer_selector", "label": "Broker / Partner", "colSpan": 6},
        {"id": "f_sig", "fieldId": "buyer_signature", "type": "signature_field", "label": "Buyer Signature", "required": True, "colSpan": 6},
        {
            "id": "f_rep",
            "fieldId": "milestones",
            "type": "repeating_section",
            "label": "Delivery Milestones",
            "minItems": 1,
            "maxItems": 5,
            "colSpan": 12,
            "itemFields": [
                {"id": "m_prod", "fieldId": "item_prod", "type": "product_selector", "label": "Product", "required": True, "colSpan": 4},
                {"id": "m_qty", "fieldId": "m_qty", "type": "number", "label": "Qty", "required": True, "colSpan": 2},
                {"id": "m_rate", "fieldId": "m_rate", "type": "number", "label": "Rate", "required": True, "colSpan": 3},
                {"id": "m_tot", "fieldId": "m_total", "type": "calculated", "label": "Total", "formula": "m_qty * m_rate", "colSpan": 3},
            ],
        },
    ]

    doc_elements = [
        {"id": "el_hdr", "type": "heading", "page": 1, "x": 12, "y": 12, "width": 120, "height": 10, "content": "INVOICE {{invoice_number}} · PO {{po_number}}"},
        {"id": "el_broker", "type": "dynamic_text", "page": 1, "x": 12, "y": 25, "width": 120, "height": 8, "content": "Broker: {{broker_customer}} | Freight: {{freight_with_gst}}"},
        {"id": "el_items", "type": "product_table", "page": 1, "x": 12, "y": 40, "width": 186, "height": 60, "bindingKey": "items_table"},
        {"id": "el_rep_tbl", "type": "repeating_table", "page": 1, "x": 12, "y": 110, "width": 186, "height": 50, "bindingKey": "milestones"},
        {"id": "el_sig", "type": "signature", "page": 1, "x": 135, "y": 180, "width": 60, "height": 25, "bindingKey": "buyer_signature", "label": "Buyer Acceptance"},
    ]

    tpl_res = client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "name": "Phase 5 Dynamic Template",
            "documentType": "gst_invoice",
            "paperSize": "A4",
            "formFields": form_fields,
            "documentElements": doc_elements,
            "bindings": [],
        },
    )
    assert tpl_res.status_code == 201, tpl_res.text
    tpl = tpl_res.json()
    assert len(tpl["formFields"]) == 7

    line_items = [{"productId": prod_id, "name": prod_label, "hsnSac": "9401", "unit": "Nos", "quantity": 1, "unitPrice": 500, "gstRate": 18}]

    # Missing required po_number + buyer_signature + milestones fails validation with HTTP 400
    r_bad_inv = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={"customerId": cust_id, "templateId": tpl["id"], "items": line_items, "customFields": {"add_freight": False}},
    )
    assert r_bad_inv.status_code == 400
    assert "Custom form validation failed" in r_bad_inv.text

    # Hidden conditional_section required field (`freight_charge`) MUST NOT block submission when add_freight is False
    r_ok_hidden = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": cust_id,
            "templateId": tpl["id"],
            "items": line_items,
            "customFields": {
                "po_number": "PO-901",
                "contact_email": "logistics@example.com",
                "add_freight": False,
                "freight_charge": 999,
                "broker_customer": cust_id,
                "buyer_signature": sig_ref,
                "milestones": [{"item_prod": prod_id, "m_qty": 3, "m_rate": 150}],
            },
        },
    )
    assert r_ok_hidden.status_code == 201, r_ok_hidden.text
    snap_hidden = r_ok_hidden.json()["snapshot"]
    # Hidden freight_with_gst omitted from snapshot customFields
    assert snap_hidden["customFields"]["freight_with_gst"] == ""
    # Customer selector resolved to name
    assert snap_hidden["customFields"]["broker_customer"] == cust_label
    # Repeating row calculated field & product selector label resolved
    rep_rows = snap_hidden["customFields"]["milestones_rows"]
    assert rep_rows[0]["m_total"] == 450
    assert rep_rows[0]["item_prod_label"] == prod_label

    # Now create invoice with add_freight=True and generate actual Playwright PDF
    r_ok_vis = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": cust_id,
            "templateId": tpl["id"],
            "issueImmediately": True,
            "items": line_items,
            "customFields": {
                "po_number": "PO-902",
                "add_freight": True,
                "freight_charge": 19.99,
                "broker_customer": cust_id,
                "buyer_signature": sig_ref,
                "milestones": [{"item_prod": prod_id, "m_qty": 2, "m_rate": 250}],
            },
        },
    )
    assert r_ok_vis.status_code == 201, r_ok_vis.text
    inv_vis = r_ok_vis.json()
    assert inv_vis["snapshot"]["customFields"]["freight_with_gst"] == 23.59

    r_pdf = client.post(f"/api/v1/documents/{inv_vis['id']}/generate", headers=headers, json={"kind": "invoice"})
    assert r_pdf.status_code in (200, 201), r_pdf.text
    r_dl = client.get(f"/api/v1/documents/{inv_vis['id']}/download?kind=invoice", headers=headers)
    assert r_dl.status_code == 200
    assert r_dl.content.startswith(b"%PDF-")

    # Also verify quotation enforces custom field validation and version pinning compatibility
    r_bad_quo = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={"customerId": cust_id, "templateId": tpl["id"], "items": line_items, "customFields": {"po_number": ""}},
    )
    assert r_bad_quo.status_code == 400
    assert "Custom form validation failed" in r_bad_quo.text

    # Update template to v2 removing fields; v1 invoice remains readable & printable
    r_v2 = client.put(
        f"/api/v1/templates/{tpl['id']}",
        headers=headers,
        json={"formFields": [{"id": "f_simple", "fieldId": "notes_v2", "type": "text", "label": "V2 Note"}]},
    )
    assert r_v2.status_code == 200
    assert r_v2.json()["currentVersion"] == 2
    r_old_inv = client.get(f"/api/v1/invoices/{inv_vis['id']}", headers=headers)
    assert r_old_inv.status_code == 200
    assert r_old_inv.json()["templateVersion"]["formFields"][0]["fieldId"] == "po_number"
