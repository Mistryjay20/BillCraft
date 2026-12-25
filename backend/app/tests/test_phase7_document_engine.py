"""PostgreSQL + Playwright Phase 7 test suite for Production PDF & Document Engine fidelity, pagination, assets, Unicode & concurrency."""

from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import struct
import time
import uuid
import zlib

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfReader
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core import database as db_mod
from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.pdf.playwright_renderer import PDFRenderError, PDFRenderTimeoutError
from app.services import document_service
from app.storage.driver import LocalStorageDriver

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://billcraft:billcraft@127.0.0.1:5432/billcraft_test",
)
BACKEND_DIR = Path(__file__).resolve().parents[2]
PT_TO_MM = 25.4 / 72.0


def _make_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """Builds a valid RGB PNG binary of arbitrary dimensions & color using stdlib zlib."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw_rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw_rows))
        + _chunk(b"IEND", b"")
    )


TINY_PNG = _make_png(2, 2, (37, 99, 235))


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
    storage_dir = tmp_path / "billcraft-phase7"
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


def _extract_pdf_info(pdf_bytes: bytes) -> dict:
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes[-256:]
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages_dims_mm = []
    texts = []
    image_count = 0
    for page in reader.pages:
        w_mm = float(page.mediabox.width) * PT_TO_MM
        h_mm = float(page.mediabox.height) * PT_TO_MM
        pages_dims_mm.append((round(w_mm, 1), round(h_mm, 1)))
        texts.append(page.extract_text() or "")
        image_count += len(page.images)
    return {
        "num_pages": len(reader.pages),
        "dims_mm": pages_dims_mm,
        "texts": texts,
        "full_text": "\n".join(texts),
        "image_count": image_count,
    }


def _make_customer(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    payload = {
        "customerName": "Aarav Mehta",
        "businessName": "Mehta Industrial Supplies",
        "customerType": "Business",
        "gstRegistrationType": "Regular",
        "phone": "+91 98250 55555",
        "email": "billing@mehtaindustrial.in",
        "gstin": "24AAACM1234A1Z5",
        "billingAddress": "88 GIDC Phase II, Vatva, Ahmedabad",
        "state": "Gujarat",
        "pincode": "382445",
        **overrides,
    }
    res = client.post("/api/v1/customers", headers=headers, json=payload)
    assert res.status_code == 201, res.text
    return res.json()


def test_phase7_all_paper_sizes_and_exact_pdf_mediabox_dimensions(client: TestClient):
    token, org_id = _register(client, "p7_sizes@example.com", "Size Owner", "Paper Matrix Co")
    headers = _auth(token, org_id)

    configs = [
        ("A4", {"size": "A4", "widthMm": 210, "heightMm": 297, "marginTopMm": 12, "marginRightMm": 12, "marginBottomMm": 12, "marginLeftMm": 12}),
        ("A5", {"size": "A5", "widthMm": 148, "heightMm": 210, "marginTopMm": 10, "marginRightMm": 10, "marginBottomMm": 10, "marginLeftMm": 10}),
        ("THERMAL_58", {"size": "THERMAL_58", "widthMm": 58, "heightMm": 160, "marginTopMm": 4, "marginRightMm": 3, "marginBottomMm": 6, "marginLeftMm": 3}),
        ("THERMAL_80", {"size": "THERMAL_80", "widthMm": 80, "heightMm": 210, "marginTopMm": 5, "marginRightMm": 4, "marginBottomMm": 8, "marginLeftMm": 4}),
        ("CUSTOM", {"size": "CUSTOM", "widthMm": 135, "heightMm": 190, "marginTopMm": 6, "marginRightMm": 6, "marginBottomMm": 6, "marginLeftMm": 6}),
    ]

    for label, cfg in configs:
        w = cfg["widthMm"]
        h = cfg["heightMm"]
        res = client.post(
            "/api/v1/templates/preview-pdf",
            headers=headers,
            json={
                "name": f"Matrix {label}",
                "documentType": "gst_invoice",
                "paperConfig": cfg,
                "formFields": [],
                "documentElements": [
                    {"id": "h1", "type": "heading", "page": 1, "x": 4, "y": 5, "width": w - 8, "height": 8, "content": f"SIZE-{label}: {{{{business_name}}}}"},
                    {"id": "t1", "type": "product_table", "page": 1, "x": 4, "y": 16, "width": w - 8, "height": 45, "content": "{{items_table}}"},
                ],
                "bindings": [],
            },
        )
        assert res.status_code == 200, res.text
        info = _extract_pdf_info(res.content)
        assert info["num_pages"] == 1
        actual_w, actual_h = info["dims_mm"][0]
        assert abs(actual_w - w) <= 1.0, f"{label} width mismatch: expected {w}, got {actual_w}"
        assert abs(actual_h - h) <= 1.0, f"{label} height mismatch: expected {h}, got {actual_h}"
        assert f"SIZE-{label}" in info["full_text"]


def test_phase7_all_elements_bindings_assets_and_no_sample_fallback_on_real_snapshot(client: TestClient):
    token, org_id = _register(client, "p7_elements@example.com", "Elements Owner", "Zenith Precision Works")
    headers = _auth(token, org_id)

    # Upload distinct org logo, decorative image, and signature
    logo_up = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=headers,
        files={"file": ("logo.png", _make_png(4, 4, (37, 99, 235)), "image/png")},
    )
    assert logo_up.status_code == 201, logo_up.text
    logo_url = logo_up.json()["url"]

    badge_up = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=headers,
        files={"file": ("iso_badge.png", _make_png(5, 5, (16, 185, 129)), "image/png")},
    )
    assert badge_up.status_code == 201, badge_up.text
    badge_url = badge_up.json()["url"]

    sig_up = client.post(
        "/api/v1/files/upload?purpose=signature",
        headers=headers,
        files={"file": ("director_sig.png", _make_png(6, 3, (17, 24, 39)), "image/png")},
    )
    assert sig_up.status_code == 201, sig_up.text
    sig_url = sig_up.json()["url"]

    # Configure business profile (leave upiId intentionally empty to verify NO fake billcraft@upi fallback on real snapshot!)
    prof_res = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=headers,
        json={
            "legalName": "Zenith Precision Works LLP",
            "tradeName": "Zenith Works",
            "gstin": "24AABCZ9999A1Z5",
            "pan": "AABCZ9999A",
            "state": "Gujarat",
            "stateCode": "24",
            "address": "Plot 99, Makarpura GIDC, Vadodara",
            "phone": "+91 98980 77777",
            "email": "finance@zenithworks.in",
            "logoUrl": logo_url,
            "upiId": "",
            "bankDetails": "SBI Vatva A/C 1122334455",
            "authorizedSignatoryName": "Kiran Joshi",
            "authorizedSignatoryDesignation": "Designated Partner",
            "signatureUrl": sig_url,
        },
    )
    assert prof_res.status_code == 200, prof_res.text

    # Customer with intentionally blank GSTIN -> verify NO "Unregistered" sample leak if not in snapshot
    customer = _make_customer(client, headers, customerName="Blank GST Buyer", businessName="Blank GST Buyer Co", gstin="")

    tpl_res = client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "name": "Complete Phase 7 Showcase",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297, "marginTopMm": 10, "marginRightMm": 10, "marginBottomMm": 10, "marginLeftMm": 10},
            "formFields": [
                {"fieldId": "po_ref", "type": "text", "label": "PO Ref", "bindingKey": "po_ref"},
                {
                    "fieldId": "dispatch_log",
                    "type": "repeating_section",
                    "label": "Dispatch Log",
                    "itemFields": [
                        {"fieldId": "pkg", "type": "text", "label": "Package"},
                        {"fieldId": "wt", "type": "text", "label": "Weight"},
                    ],
                },
            ],
            "documentElements": [
                {"id": "e_border", "type": "border", "page": 1, "x": 6, "y": 6, "width": 198, "height": 285, "style": {"borderColor": "#CBD5E1", "borderWidth": 1}},
                {"id": "e_logo", "type": "company_logo", "page": 1, "x": 10, "y": 10, "width": 20, "height": 20, "bindingKey": "business_logo"},
                {"id": "e_img", "type": "image", "page": 1, "x": 33, "y": 10, "width": 16, "height": 16, "style": {"src": badge_url}},
                {"id": "e_hdr", "type": "heading", "page": 1, "x": 52, "y": 10, "width": 95, "height": 9, "content": "{{business_legal_name}}"},
                {"id": "e_sub", "type": "subheading", "page": 1, "x": 52, "y": 19, "width": 95, "height": 7, "content": "TAX INVOICE :: {{invoice_number}}"},
                {"id": "e_biz_pan", "type": "business_pan", "page": 1, "x": 52, "y": 26, "width": 95, "height": 6, "content": "PAN: {{business_pan}} | GST: {{business_gstin}}"},
                {"id": "e_cust", "type": "customer_name", "page": 1, "x": 10, "y": 36, "width": 90, "height": 7, "content": "Bill To: {{customer_name}}"},
                {"id": "e_cust_gst", "type": "customer_gstin", "page": 1, "x": 10, "y": 43, "width": 90, "height": 6, "content": "CustGST:[{{customer_gstin}}]"},
                {"id": "e_dyn", "type": "dynamic_text", "page": 1, "x": 110, "y": 36, "width": 85, "height": 7, "content": "PO Ref: {{po_ref}}"},
                {"id": "e_div", "type": "divider", "page": 1, "x": 10, "y": 52, "width": 188, "height": 1, "style": {"strokeStyle": "dashed", "strokeColor": "#64748B"}},
                {"id": "e_tbl", "type": "product_table", "page": 1, "x": 10, "y": 56, "width": 188, "height": 50, "content": "{{items_table}}", "style": {"showHsn": True, "showTax": True, "showDiscount": True, "showUnit": True}},
                {"id": "e_rep", "type": "repeating_table", "page": 1, "x": 10, "y": 112, "width": 188, "height": 30, "bindingKey": "dispatch_log"},
                {"id": "e_words", "type": "amount_in_words", "page": 1, "x": 10, "y": 148, "width": 115, "height": 12, "content": "Words: {{amount_in_words}}"},
                {"id": "e_tot", "type": "grand_total", "page": 1, "x": 130, "y": 148, "width": 68, "height": 10, "content": "Grand Total: {{grand_total}}"},
                {"id": "e_qr", "type": "qr_code", "page": 1, "x": 10, "y": 166, "width": 24, "height": 24, "bindingKey": "qr_payload", "content": "{{qr_payload}}"},
                {"id": "e_bc", "type": "barcode", "page": 1, "x": 40, "y": 170, "width": 55, "height": 14, "bindingKey": "barcode_value", "content": "{{barcode_value}}"},
                {"id": "e_sig", "type": "signature", "page": 1, "x": 135, "y": 168, "width": 60, "height": 18, "content": "{{authorized_signatory_name}}\n{{authorized_signatory_designation}}"},
                {"id": "e_pg", "type": "page_number", "page": 1, "x": 150, "y": 280, "width": 48, "height": 6},
            ],
            "bindings": [],
        },
    )
    assert tpl_res.status_code == 201, tpl_res.text
    tpl = tpl_res.json()

    inv_res = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": tpl["id"],
            "issueDate": "2026-11-14",
            "dueDate": "2026-11-29",
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "customFields": {
                "po_ref": "PO-ZEN-771",
                "dispatch_log": [{"pkg": "Crate-A1", "wt": "42 kg"}],
            },
            "items": [
                {"name": "CNC Spindle Assembly", "hsnSac": "8466", "unit": "Nos", "quantity": 2, "unitPrice": 5000, "discountPercent": 0, "gstRate": 18}
            ],
        },
    )
    assert inv_res.status_code == 201, inv_res.text
    inv = inv_res.json()

    gen = client.post(f"/api/v1/documents/{inv['id']}/generate", headers=headers, json={"kind": "invoice"})
    assert gen.status_code == 201, gen.text
    dl = client.get(f"/api/v1/documents/{inv['id']}/download?kind=invoice", headers=headers)
    assert dl.status_code == 200

    info = _extract_pdf_info(dl.content)
    txt = info["full_text"]
    assert "Zenith Precision Works LLP" in txt
    assert "AABCZ9999A" in txt
    assert "Blank GST Buyer Co" in txt
    assert "PO-ZEN-771" in txt
    assert "CNC Spindle Assembly" in txt
    assert "Crate-A1" in txt
    assert "42 kg" in txt
    assert "Kiran Joshi" in txt
    assert "Designated Partner" in txt
    assert "Page 1 of 1" in txt
    # Verify NO sample/placeholder strings leaked into real snapshot PDF
    assert "billcraft@upi" not in txt.lower()
    assert "CustGST:[]" in txt
    assert "Unregistered" not in txt
    # Embedded raster assets (logo + badge + signature = 3 embedded PNG images)
    assert info["image_count"] >= 3


def test_phase7_multipage_product_table_repeating_section_and_long_text_overflow(client: TestClient):
    token, org_id = _register(client, "p7_multipage@example.com", "Flow Owner", "Mega Distributors")
    headers = _auth(token, org_id)
    customer = _make_customer(client, headers)

    long_notes = " ".join([f"CLAUSE-{i}: Delivery subject to standard inspection and warranty." for i in range(1, 22)])

    tpl = client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "name": "Multi-Page Overflow A4",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297, "marginTopMm": 10, "marginRightMm": 10, "marginBottomMm": 12, "marginLeftMm": 10},
            "formFields": [
                {
                    "fieldId": "batch_manifest",
                    "type": "repeating_section",
                    "label": "Batch Manifest",
                    "itemFields": [
                        {"fieldId": "batch_no", "type": "text", "label": "Batch"},
                        {"fieldId": "lot_qty", "type": "text", "label": "Lot Qty"},
                    ],
                }
            ],
            "documentElements": [
                {"id": "hdr", "type": "heading", "page": 1, "x": 10, "y": 10, "width": 180, "height": 10, "content": "{{business_name}} - {{invoice_number}}"},
                {"id": "cust", "type": "customer_name", "page": 1, "x": 10, "y": 22, "width": 180, "height": 8, "content": "Customer: {{customer_name}}"},
                {"id": "tbl", "type": "product_table", "page": 1, "x": 10, "y": 34, "width": 190, "height": 80, "content": "{{items_table}}"},
                {"id": "rep", "type": "repeating_table", "page": 1, "x": 10, "y": 122, "width": 190, "height": 25, "bindingKey": "batch_manifest"},
                {"id": "terms", "type": "terms_and_conditions", "page": 1, "x": 10, "y": 152, "width": 190, "height": 16, "content": "{{terms_and_conditions}}"},
                {"id": "gtot", "type": "grand_total", "page": 1, "x": 130, "y": 175, "width": 70, "height": 10, "content": "Grand Total: {{grand_total}}"},
                {"id": "sig", "type": "signature", "page": 1, "x": 140, "y": 190, "width": 55, "height": 16, "content": "Authorized Signatory\n{{business_name}}"},
            ],
            "bindings": [],
        },
    ).json()

    items = [
        {"name": f"Catalog Item {i:02d}", "hsnSac": "8471", "unit": "Nos", "quantity": 1, "unitPrice": 100, "gstRate": 18}
        for i in range(1, 46)
    ]
    manifest_rows = [{"batch_no": f"B-{j:03d}", "lot_qty": f"{j * 10} pcs"} for j in range(1, 13)]

    inv = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": tpl["id"],
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "notes": long_notes,
            "customFields": {"batch_manifest": manifest_rows},
            "items": items,
        },
    ).json()

    dl = client.get(f"/api/v1/documents/{inv['id']}/download?kind=invoice", headers=headers)
    assert dl.status_code == 200
    info = _extract_pdf_info(dl.content)

    assert info["num_pages"] >= 2, f"Expected multi-page overflow PDF, got {info['num_pages']} page(s)"
    txt = info["full_text"]
    # Every single one of the 45 items must appear without clipping
    for i in range(1, 46):
        assert f"Catalog Item {i:02d}" in txt, f"Clipped product row Catalog Item {i:02d}"
    # Every repeating section row & long text tail & trailing grand total + signature must appear
    for j in range(1, 13):
        assert f"B-{j:03d}" in txt, f"Clipped repeating row B-{j:03d}"
    assert "CLAUSE-21" in txt
    assert "Grand Total:" in txt
    assert "Authorized Signatory" in txt
    assert "Page 1 of" in txt


def test_phase7_unicode_indian_languages_and_currency_glyphs(client: TestClient):
    token, org_id = _register(client, "p7_unicode@example.com", "Unicode Owner", "श्री गणेश एंटरप्राइजेज")
    headers = _auth(token, org_id)
    customer = _make_customer(client, headers, customerName="सूरत टेक्सटाइल्स", businessName="સુરત ટેક્સટાઇલ")

    tpl = client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "name": "Multilingual Indic A4",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
            "formFields": [{"fieldId": "greeting", "type": "text", "label": "Greeting"}],
            "documentElements": [
                {"id": "u_biz", "type": "heading", "page": 1, "x": 10, "y": 12, "width": 180, "height": 10, "content": "{{business_name}} — {{invoice_number}}"},
                {"id": "u_cust", "type": "customer_name", "page": 1, "x": 10, "y": 26, "width": 180, "height": 8, "content": "ग्राहक / ગ્રાહક: {{customer_name}}"},
                {"id": "u_msg", "type": "custom_text", "page": 1, "x": 10, "y": 36, "width": 180, "height": 8, "content": "नोट: {{greeting}}"},
                {"id": "u_tbl", "type": "product_table", "page": 1, "x": 10, "y": 48, "width": 185, "height": 60, "content": "{{items_table}}"},
                {"id": "u_tot", "type": "grand_total", "page": 1, "x": 120, "y": 115, "width": 75, "height": 10, "content": "कुल: {{grand_total}}"},
            ],
            "bindings": [],
        },
    ).json()

    inv = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": tpl["id"],
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "customFields": {"greeting": "नमस्ते भारत"},
            "items": [{"name": "कार्यालय कुर्सी / ખુરશી", "hsnSac": "9401", "quantity": 2, "unitPrice": 1500, "gstRate": 18}],
        },
    ).json()

    dl = client.get(f"/api/v1/documents/{inv['id']}/download?kind=invoice", headers=headers)
    assert dl.status_code == 200
    info = _extract_pdf_info(dl.content)
    txt = info["full_text"]
    assert "₹" in txt
    assert any(ord(ch) >= 0x0900 and ord(ch) <= 0x097F for ch in txt), "Expected Devanagari Unicode glyphs in PDF"
    assert any(ord(ch) >= 0x0A80 and ord(ch) <= 0x0AFF for ch in txt), "Expected Gujarati Unicode glyphs in PDF"


def test_phase7_snapshot_reproducibility_draft_freshness_asset_security_and_isolation(client: TestClient):
    token_a, org_a = _register(client, "p7_sec_a@example.com", "Owner A", "Original Snapshot Co")
    headers_a = _auth(token_a, org_a)
    customer_a = _make_customer(client, headers_a, businessName="Original Buyer Co")

    token_b, org_b = _register(client, "p7_sec_b@example.com", "Owner B", "Foreign Org B")
    headers_b = _auth(token_b, org_b)
    foreign_img = client.post(
        "/api/v1/files/upload?purpose=form_upload",
        headers=headers_b,
        files={"file": ("secret_b.png", TINY_PNG, "image/png")},
    ).json()

    # Template includes: missing org fileId, cross-org fileId, and blocked external URL
    missing_uuid = str(uuid.uuid4())
    tpl = client.post(
        "/api/v1/templates",
        headers=headers_a,
        json={
            "name": "Repro Template V1",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
            "formFields": [],
            "documentElements": [
                {"id": "img_missing", "type": "image", "page": 1, "x": 10, "y": 10, "width": 16, "height": 16, "style": {"src": f"/api/v1/files/{missing_uuid}"}},
                {"id": "img_foreign", "type": "image", "page": 1, "x": 28, "y": 10, "width": 16, "height": 16, "style": {"src": foreign_img["url"]}},
                {"id": "img_ext", "type": "image", "page": 1, "x": 46, "y": 10, "width": 16, "height": 16, "style": {"src": "https://127.0.0.1:9999/should_not_fetch.png"}},
                {"id": "h1", "type": "heading", "page": 1, "x": 10, "y": 30, "width": 170, "height": 10, "content": "V1-LAYOUT: {{business_name}} | {{customer_name}}"},
                {"id": "t1", "type": "product_table", "page": 1, "x": 10, "y": 44, "width": 185, "height": 60, "content": "{{items_table}}"},
                {"id": "n1", "type": "terms_and_conditions", "page": 1, "x": 10, "y": 120, "width": 180, "height": 16, "content": "Notes: {{terms_and_conditions}}"},
            ],
            "bindings": [],
        },
    ).json()

    # 1. Draft Freshness: create Draft -> download PDF -> edit Draft -> download PDF again
    draft = client.post(
        "/api/v1/invoices",
        headers=headers_a,
        json={
            "customerId": customer_a["id"],
            "templateId": tpl["id"],
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": False,
            "notes": "DRAFT-ALPHA-NOTES",
            "items": [{"name": "Draft Widget One", "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        },
    ).json()

    dl1 = client.get(f"/api/v1/documents/{draft['id']}/download?kind=invoice", headers=headers_a)
    assert dl1.status_code == 200
    txt1 = _extract_pdf_info(dl1.content)["full_text"]
    assert "Draft Widget One" in txt1
    assert "DRAFT-ALPHA-NOTES" in txt1
    # Foreign & missing images were safely skipped (0 embedded raster images, graceful fallback)
    assert _extract_pdf_info(dl1.content)["image_count"] == 0

    time.sleep(0.05)  # ensure updated_at strictly advances past file_rec.created_at
    upd = client.put(
        f"/api/v1/invoices/{draft['id']}",
        headers=headers_a,
        json={
            "notes": "DRAFT-BETA-UPDATED",
            "items": [{"name": "Draft Widget Revised", "quantity": 2, "unitPrice": 750, "gstRate": 18}],
        },
    )
    assert upd.status_code == 200, upd.text
    dl2 = client.get(f"/api/v1/documents/{draft['id']}/download?kind=invoice", headers=headers_a)
    assert dl2.status_code == 200
    txt2 = _extract_pdf_info(dl2.content)["full_text"]
    assert "Draft Widget Revised" in txt2
    assert "DRAFT-BETA-UPDATED" in txt2

    # 2. Issued Reproducibility: issue invoice, then mutate Business, Customer, and Template v2
    issued = client.post(f"/api/v1/invoices/{draft['id']}/issue", headers=headers_a).json()
    client.put(
        f"/api/v1/organizations/{org_a}/business-profile",
        headers=headers_a,
        json={"businessName": "MUTATED POST ISSUE CO"},
    )
    client.put(
        f"/api/v1/customers/{customer_a['id']}",
        headers=headers_a,
        json={"businessName": "MUTATED BUYER NAME"},
    )
    client.put(
        f"/api/v1/templates/{tpl['id']}",
        headers=headers_a,
        json={
            "name": "Mutated V2",
            "documentType": "gst_invoice",
            "paperConfig": tpl["paperConfig"],
            "formFields": [],
            "documentElements": [
                {"id": "h2", "type": "heading", "page": 1, "x": 10, "y": 10, "width": 170, "height": 10, "content": "V2-MUTATED-LAYOUT"}
            ],
            "bindings": [],
        },
    )

    regen = client.post(f"/api/v1/documents/{issued['id']}/generate", headers=headers_a, json={"kind": "invoice"})
    assert regen.status_code == 201, regen.text
    repro_dl = client.get(f"/api/v1/documents/{issued['id']}/download?kind=invoice", headers=headers_a)
    assert repro_dl.status_code == 200
    repro_txt = _extract_pdf_info(repro_dl.content)["full_text"]
    assert "V1-LAYOUT" in repro_txt
    assert "Original Snapshot Co" in repro_txt
    assert "Original Buyer Co" in repro_txt
    assert "V2-MUTATED-LAYOUT" not in repro_txt
    assert "MUTATED POST ISSUE CO" not in repro_txt

    # 3. Cross-org PDF & asset isolation
    assert client.post(f"/api/v1/documents/{issued['id']}/generate", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/documents/{issued['id']}/download", headers=headers_b).status_code == 404
    assert client.get(foreign_img["url"], headers=headers_a).status_code == 404


def test_phase7_concurrent_pdf_generation_and_error_handling(client: TestClient, monkeypatch):
    token, org_id = _register(client, "p7_conc@example.com", "Concurrent Owner", "Parallel Render Ltd")
    headers = _auth(token, org_id)
    customer = _make_customer(client, headers)

    tpl = client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "name": "Concurrency A4",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
            "formFields": [],
            "documentElements": [
                {"id": "h1", "type": "heading", "page": 1, "x": 10, "y": 10, "width": 170, "height": 10, "content": "{{invoice_number}} :: {{business_name}}"},
                {"id": "t1", "type": "product_table", "page": 1, "x": 10, "y": 24, "width": 185, "height": 50, "content": "{{items_table}}"},
            ],
            "bindings": [],
        },
    ).json()

    inv_ids = []
    for k in range(6):
        inv = client.post(
            "/api/v1/invoices",
            headers=headers,
            json={
                "customerId": customer["id"],
                "templateId": tpl["id"],
                "placeOfSupply": "Gujarat",
                "isGst": True,
                "issueImmediately": True,
                "items": [{"name": f"Parallel Item {k}", "quantity": 1, "unitPrice": 100 + k, "gstRate": 18}],
            },
        ).json()
        inv_ids.append(inv["id"])

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(client.post, f"/api/v1/documents/{iid}/generate", headers=headers) for iid in inv_ids]
        results = [f.result() for f in futs]

    assert all(r.status_code == 201 for r in results), [r.text for r in results]
    for iid in inv_ids:
        dl = client.get(f"/api/v1/documents/{iid}/download", headers=headers)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF-")

    # Verify Playwright timeout / crash error handling maps cleanly to 504 / 502
    async def _raise_timeout(*args, **kwargs):
        raise PDFRenderTimeoutError("Simulated Chromium timeout")

    monkeypatch.setattr(document_service, "render_html_to_pdf", _raise_timeout)
    t_res = client.post(f"/api/v1/documents/{inv_ids[0]}/generate", headers=headers)
    assert t_res.status_code == 504

    async def _raise_crash(*args, **kwargs):
        raise PDFRenderError("Simulated Chromium crash")

    monkeypatch.setattr(document_service, "render_html_to_pdf", _raise_crash)
    c_res = client.post(f"/api/v1/documents/{inv_ids[0]}/generate", headers=headers)
    assert c_res.status_code == 502
