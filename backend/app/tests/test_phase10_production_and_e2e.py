"""Phase 10 Production Readiness, Security Hardening, and 21-Step End-to-End Business Acceptance Tests."""

import csv
from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core import database as db_mod
from app.core.config import Settings
from app.core.database import get_db
from app.core.logging_config import redact_sensitive_text
from app.core.rate_limit import limiter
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

    limiter.reset()
    monkeypatch.setattr(db_mod, "engine", pg_engine)
    storage_dir = tmp_path / "billcraft-phase10"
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
    limiter.reset()


def _auth(token: str, org_id: str | None = None, ip: str = "198.51.100.10") -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Forwarded-For": ip,
    }
    if org_id:
        headers["X-Organization-Id"] = org_id
    return headers


def test_production_config_validation_and_secret_redaction():
    # Rejects default dev secret in production
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(
            ENVIRONMENT="production",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET="billcraft-dev-jwt-secret-change-in-production",
            JWT_REFRESH_SECRET="b" * 40,
            CORS_ORIGINS="https://billcraft.example.com",
        )

    # Rejects identical access & refresh secrets in production
    with pytest.raises(ValueError, match="distinct"):
        Settings(
            ENVIRONMENT="production",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET="x" * 48,
            JWT_REFRESH_SECRET="x" * 48,
            CORS_ORIGINS="https://billcraft.example.com",
        )

    # Rejects wildcard CORS in production
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            ENVIRONMENT="production",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET="a" * 48,
            JWT_REFRESH_SECRET="b" * 48,
            CORS_ORIGINS="*",
        )

    # Valid production config disables API docs and raw error exposure
    prod_cfg = Settings(
        ENVIRONMENT="production",
        DATABASE_URL=TEST_DB_URL,
        JWT_SECRET="a" * 48,
        JWT_REFRESH_SECRET="b" * 48,
        CORS_ORIGINS="https://billcraft.example.com,https://tauri.localhost",
    )
    assert prod_cfg.docs_enabled is False
    assert prod_cfg.expose_error_details is False

    # Log secret redaction masks Bearer JWTs and DB credentials
    sample = "Failed calling Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def on postgresql+psycopg://billcraft:supersecret@db:5432/billcraft"
    redacted = redact_sensitive_text(sample)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "supersecret" not in redacted
    assert "[REDACTED]" in redacted


def test_security_hardening_rate_limiting_replay_containment_and_health(client: TestClient):
    # Health, DB, Storage, and Readiness checks
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.headers.get("x-content-type-options") == "nosniff"
    assert h.headers.get("x-frame-options") == "DENY"
    assert h.headers.get("x-request-id")

    assert client.get("/api/v1/health/db").status_code == 200
    st = client.get("/api/v1/health/storage")
    assert st.status_code == 200
    assert st.json()["status"] == "ok"

    rd = client.get("/api/v1/health/ready")
    assert rd.status_code == 200
    assert rd.json()["status"] == "ready"

    # Register user & verify refresh token rotation + replay containment
    reg = client.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": "203.0.113.50"},
        json={
            "email": "security10@example.com",
            "password": "StrongPassword!123",
            "fullName": "Security Owner",
            "organizationName": "Hardened Systems Pvt Ltd",
        },
    )
    assert reg.status_code == 201, reg.text
    rt1 = reg.json()["refreshToken"]

    rot = client.post(
        "/api/v1/auth/refresh",
        headers={"X-Forwarded-For": "203.0.113.50"},
        json={"refreshToken": rt1},
    )
    assert rot.status_code == 200
    rt2 = rot.json()["refreshToken"]
    assert rt2 != rt1

    # Replaying already-rotated rt1 triggers 401 AND revokes active rt2
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={"X-Forwarded-For": "203.0.113.50"},
        json={"refreshToken": rt1},
    )
    assert replay.status_code == 401

    after_replay = client.post(
        "/api/v1/auth/refresh",
        headers={"X-Forwarded-For": "203.0.113.50"},
        json={"refreshToken": rt2},
    )
    assert after_replay.status_code == 401

    # Rate limit enforcement on /auth/login (15/minute per client IP)
    attacker_ip = "203.0.113.99"
    statuses = []
    for _ in range(17):
        res = client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": attacker_ip},
            json={"email": "security10@example.com", "password": "WrongPassword!"},
        )
        statuses.append(res.status_code)
    assert 401 in statuses
    assert statuses[-1] == 429


def test_phase10_end_to_end_21_step_business_workflow(client: TestClient):
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    due_iso = (today + timedelta(days=15)).isoformat()
    ip = "198.51.100.77"

    # 1. Register Organization A
    reg_a = client.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": ip},
        json={
            "email": "e2e_owner@kinetix.in",
            "password": "Kinetix@2026!",
            "fullName": "Karan Mehta",
            "organizationName": "Kinetix Industrial Pvt Ltd",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    token_a = reg_a.json()["accessToken"]
    org_a = reg_a.json()["organizations"][0]["id"]

    # Create Staff user for RBAC check in step 17
    staff_res = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth(token_a, org_a, ip),
        json={
            "fullName": "Neha Staff",
            "email": "e2e_staff@kinetix.in",
            "password": "Staff@2026!",
            "role": "Staff",
        },
    )
    assert staff_res.status_code == 201
    staff_token = client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": ip},
        json={"email": "e2e_staff@kinetix.in", "password": "Staff@2026!"},
    ).json()["accessToken"]

    # 2. Configure business profile
    bp_res = client.put(
        f"/api/v1/organizations/{org_a}/business-profile",
        headers=_auth(token_a, org_a, ip),
        json={
            "businessName": "Kinetix Industrial",
            "legalName": "Kinetix Industrial Private Limited",
            "tradeName": "Kinetix Industrial",
            "gstin": "24AABCK1234F1Z5",
            "state": "Gujarat",
            "stateCode": "24",
            "address": "Plot 14, GIDC Sachin, Surat",
            "bankDetails": "HDFC Bank · A/C 502000123456 · IFSC HDFC0000123",
            "upiId": "kinetix@hdfcbank",
            "authorizedSignatoryName": "Karan Mehta",
        },
    )
    assert bp_res.status_code == 200, bp_res.text

    # 3. Add customers (intra-state + inter-state)
    cust_gj = client.post(
        "/api/v1/customers",
        headers=_auth(token_a, org_a, ip),
        json={
            "customerName": "Ankit Desai",
            "businessName": "Apex Textile Mills",
            "phone": "+91 98250 55443",
            "email": "accounts@apextextiles.in",
            "gstin": "24AABCA9999K1Z2",
            "state": "Gujarat",
            "billingAddress": "Ring Road, Surat",
        },
    )
    assert cust_gj.status_code == 201
    cust_id = cust_gj.json()["id"]

    cust_mh = client.post(
        "/api/v1/customers",
        headers=_auth(token_a, org_a, ip),
        json={
            "customerName": "Priya Nair",
            "businessName": "Sahyadri Robotics",
            "phone": "+91 98220 77889",
            "state": "Maharashtra",
            "billingAddress": "Chakan MIDC, Pune",
        },
    )
    assert cust_mh.status_code == 201

    # 4. Add products & services
    prod = client.post(
        "/api/v1/products",
        headers=_auth(token_a, org_a, ip),
        json={
            "itemType": "product",
            "productName": "Servo Drive Controller",
            "productCode": "SDC-400",
            "hsnSac": "8504",
            "unit": "Nos",
            "price": 5000.0,
            "gstRate": 18,
            "category": "Automation",
        },
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]

    svc = client.post(
        "/api/v1/products",
        headers=_auth(token_a, org_a, ip),
        json={
            "itemType": "service",
            "productName": "On-Site Commissioning",
            "productCode": "SVC-101",
            "hsnSac": "9987",
            "unit": "Visit",
            "price": 2000.0,
            "gstRate": 18,
            "category": "Engineering Services",
        },
    )
    assert svc.status_code == 201
    svc_id = svc.json()["id"]

    # 5 & 6. Create custom document templates + custom form fields (invoice & quotation)
    inv_tpl_res = client.post(
        "/api/v1/templates",
        headers=_auth(token_a, org_a, ip),
        json={
            "name": "Kinetix Standard Tax Invoice",
            "documentType": "gst_invoice",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
            "formFields": [
                {
                    "id": "f_po",
                    "fieldId": "po_number",
                    "label": "Purchase Order #",
                    "type": "text",
                    "required": True,
                },
                {
                    "id": "f_disp",
                    "fieldId": "dispatch_mode",
                    "label": "Dispatch Mode",
                    "type": "dropdown",
                    "options": ["Road Freight", "Air Express"],
                    "required": False,
                },
            ],
            "documentElements": [
                {"id": "el-biz", "type": "business_name", "x": 12, "y": 12, "width": 100, "height": 10, "content": "{{business_name}}", "page": 1},
                {"id": "el-po", "type": "dynamic_text", "x": 12, "y": 24, "width": 90, "height": 8, "content": "PO: {{po_number}}", "page": 1},
                {"id": "el-tbl", "type": "product_table", "x": 12, "y": 38, "width": 186, "height": 95, "page": 1},
                {"id": "el-tot", "type": "grand_total", "x": 130, "y": 145, "width": 68, "height": 12, "content": "Grand Total: {{grand_total}}", "page": 1},
            ],
            "bindings": [],
        },
    )
    assert inv_tpl_res.status_code == 201, inv_tpl_res.text
    inv_tpl_id = inv_tpl_res.json()["id"]

    quo_tpl_res = client.post(
        "/api/v1/templates",
        headers=_auth(token_a, org_a, ip),
        json={
            "name": "Kinetix Standard Quotation",
            "documentType": "quotation",
            "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
            "formFields": [{"id": "f_deliv", "fieldId": "delivery_weeks", "label": "Delivery (Weeks)", "type": "number", "required": False}],
            "documentElements": [
                {"id": "q-biz", "type": "business_name", "x": 12, "y": 12, "width": 100, "height": 10, "content": "{{business_name}}", "page": 1},
                {"id": "q-tbl", "type": "product_table", "x": 12, "y": 36, "width": 186, "height": 95, "page": 1},
                {"id": "q-tot", "type": "grand_total", "x": 130, "y": 145, "width": 68, "height": 12, "content": "Total: {{grand_total}}", "page": 1},
            ],
            "bindings": [],
        },
    )
    assert quo_tpl_res.status_code == 201
    quo_tpl_id = quo_tpl_res.json()["id"]

    # 7. Create a Draft invoice
    draft_inv = client.post(
        "/api/v1/invoices",
        headers=_auth(token_a, org_a, ip),
        json={
            "customerId": cust_id,
            "templateId": inv_tpl_id,
            "issueDate": today_iso,
            "dueDate": due_iso,
            "issueImmediately": False,
            "customFields": {"po_number": "PO-1001", "dispatch_mode": "Road Freight"},
            "items": [
                {"productId": prod_id, "name": "Servo Drive Controller", "hsnSac": "8504", "quantity": 1, "unitPrice": 5000.0, "gstRate": 18}
            ],
        },
    )
    assert draft_inv.status_code == 201, draft_inv.text
    inv_id = draft_inv.json()["id"]
    assert draft_inv.json()["status"] == "Draft"

    # 8. Save and resume/update draft invoice
    upd_inv = client.put(
        f"/api/v1/invoices/{inv_id}",
        headers=_auth(token_a, org_a, ip),
        json={
            "customFields": {"po_number": "PO-1001-REV", "dispatch_mode": "Air Express"},
            "items": [
                {"productId": prod_id, "name": "Servo Drive Controller", "hsnSac": "8504", "quantity": 1, "unitPrice": 5000.0, "gstRate": 18},
                {"productId": svc_id, "name": "On-Site Commissioning", "hsnSac": "9987", "quantity": 1, "unitPrice": 2000.0, "gstRate": 18},
            ],
        },
    )
    assert upd_inv.status_code == 200
    assert upd_inv.json()["grandTotal"] == 8260.0  # (5000 + 2000) * 1.18

    # 9. Issue invoice
    iss_inv = client.post(f"/api/v1/invoices/{inv_id}/issue", headers=_auth(token_a, org_a, ip))
    assert iss_inv.status_code == 200
    assert iss_inv.json()["status"] == "Issued"
    snapshot_before_payments = client.get(
        f"/api/v1/invoices/{inv_id}",
        headers=_auth(token_a, org_a, ip),
    ).json()["snapshot"]

    # 10. Generate and download PDF (verify headers & binary)
    gen_pdf = client.post(
        f"/api/v1/documents/{inv_id}/generate",
        headers=_auth(token_a, org_a, ip),
        json={"kind": "invoice"},
    )
    assert gen_pdf.status_code == 201
    dl_pdf = client.get(
        f"/api/v1/documents/{inv_id}/download?kind=invoice",
        headers=_auth(token_a, org_a, ip),
    )
    assert dl_pdf.status_code == 200
    assert dl_pdf.headers.get("content-type") == "application/pdf"
    assert dl_pdf.headers.get("x-content-type-options") == "nosniff"
    assert dl_pdf.headers.get("cache-control") == "no-store"
    assert dl_pdf.content.startswith(b"%PDF-1.")

    # 11. Create Quotation & transition to Sent
    quo_res = client.post(
        "/api/v1/quotations",
        headers=_auth(token_a, org_a, ip),
        json={
            "customerId": cust_id,
            "templateId": quo_tpl_id,
            "issueDate": today_iso,
            "validUntil": due_iso,
            "customFields": {"delivery_weeks": 2},
            "items": [
                {"productId": prod_id, "name": "Servo Drive Controller", "hsnSac": "8504", "quantity": 2, "unitPrice": 5000.0, "gstRate": 18}
            ],
        },
    )
    assert quo_res.status_code == 201
    quo_id = quo_res.json()["id"]
    assert client.post(
        f"/api/v1/quotations/{quo_id}/transition",
        headers=_auth(token_a, org_a, ip),
        json={"status": "Sent"},
    ).status_code == 200

    # 12. Share quotation with customer (public share link)
    sl_res = client.post(
        f"/api/v1/quotations/{quo_id}/share-links",
        headers=_auth(token_a, org_a, ip),
        json={"expiresInDays": 10, "allowPdfDownload": True},
    )
    assert sl_res.status_code == 201
    share_token = sl_res.json()["shareToken"]
    assert client.get(f"/api/v1/public/quotations/{share_token}").status_code == 200

    # 13. Record customer response (Accepted)
    resp_res = client.post(
        f"/api/v1/public/quotations/{share_token}/respond",
        headers={"X-Forwarded-For": ip},
        json={"responseType": "Accepted", "responderName": "Ankit Desai", "comment": "Approved for dispatch"},
    )
    assert resp_res.status_code == 200
    assert resp_res.json()["status"] == "Accepted"

    # 14. Convert quotation into invoice
    conv_res = client.post(f"/api/v1/quotations/{quo_id}/convert", headers=_auth(token_a, org_a, ip))
    assert conv_res.status_code == 201
    conv_inv_id = conv_res.json()["invoiceId"]
    assert conv_inv_id != inv_id

    # 15. Record partial payment (₹3,260.00 of ₹8,260.00)
    pay1 = client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        headers=_auth(token_a, org_a, ip),
        json={"amount": 3260.0, "paymentDate": today_iso, "paymentMethod": "UPI", "referenceNumber": "UPI-101"},
    )
    assert pay1.status_code == 200
    assert pay1.json()["status"] == "Partially Paid"
    assert pay1.json()["outstandingBalance"] == 5000.0

    # 16. Record remaining payment (₹5,000.00 -> Paid)
    pay2 = client.post(
        f"/api/v1/invoices/{inv_id}/payments",
        headers=_auth(token_a, org_a, ip),
        json={"amount": 5000.0, "paymentDate": today_iso, "paymentMethod": "Bank Transfer", "referenceNumber": "NEFT-202"},
    )
    assert pay2.status_code == 200
    assert pay2.json()["status"] == "Paid"
    pay2_id = pay2.json()["payment"]["id"]

    # 17. Reverse a payment in controlled test (Staff blocked 403, Owner allowed 200; snapshot immutable)
    assert (
        client.post(
            f"/api/v1/invoices/{inv_id}/payments/{pay2_id}/reverse",
            headers=_auth(staff_token, org_a, ip),
            json={"reason": "Unauthorized staff test"},
        ).status_code
        == 403
    )
    rev = client.post(
        f"/api/v1/invoices/{inv_id}/payments/{pay2_id}/reverse",
        headers=_auth(token_a, org_a, ip),
        json={"reason": "Controlled E2E reversal"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "Partially Paid"
    assert rev.json()["amountPaid"] == 3260.0
    assert client.get(f"/api/v1/invoices/{inv_id}", headers=_auth(token_a, org_a, ip)).json()["snapshot"] == snapshot_before_payments

    # 18. Review customer ledger
    ledger = client.get(f"/api/v1/customers/{cust_id}/documents", headers=_auth(token_a, org_a, ip)).json()
    # Two issued invoices: 8260 + 11800 = 20060; paid: 3260; outstanding: 16800
    assert ledger["summary"]["totalInvoicedAmount"] == 20060.0
    assert ledger["summary"]["totalPaidAmount"] == 3260.0
    assert ledger["summary"]["outstandingBalance"] == 16800.0
    assert ledger["summary"]["convertedQuotationCount"] == 1

    # 19. Review dashboard and reports
    dash = client.get(f"/api/v1/reports/dashboard?from={today_iso}&to={today_iso}", headers=_auth(token_a, org_a, ip)).json()
    assert dash["stats"]["totalInvoicedAmount"] == 20060.0
    assert dash["stats"]["totalCollectedAmount"] == 3260.0
    assert dash["stats"]["quotationConversionRate"] == 100.0

    sales = client.get("/api/v1/reports/sales", headers=_auth(token_a, org_a, ip)).json()
    assert sales["summary"]["invoicedGrandTotal"] == 20060.0
    assert sales["summary"]["collectedAmount"] == 3260.0

    inv_rep = client.get("/api/v1/reports/invoices", headers=_auth(token_a, org_a, ip)).json()
    assert inv_rep["summary"]["totalCount"] == 2

    quo_rep = client.get("/api/v1/reports/quotations", headers=_auth(token_a, org_a, ip)).json()
    assert quo_rep["summary"]["convertedCount"] == 1

    gst_rep = client.get("/api/v1/reports/gst", headers=_auth(token_a, org_a, ip)).json()
    assert gst_rep["isStatutoryReturn"] is False
    assert gst_rep["totals"]["taxableValue"] == 17000.0
    assert gst_rep["totals"]["totalTax"] == 3060.0

    # 20. Export CSV, Excel (.xlsx), and PDF reports
    csv_exp = client.get("/api/v1/reports/export?reportType=sales&format=csv", headers=_auth(token_a, org_a, ip))
    assert csv_exp.status_code == 200
    assert len(list(csv.reader(io.StringIO(csv_exp.content.decode("utf-8-sig"))))) >= 2

    xlsx_exp = client.get("/api/v1/reports/export?reportType=gst&format=xlsx", headers=_auth(token_a, org_a, ip))
    assert xlsx_exp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_exp.content))
    assert "GST Management Summary Report" in wb.sheetnames

    pdf_exp = client.get("/api/v1/reports/export?reportType=invoices&format=pdf", headers=_auth(token_a, org_a, ip))
    assert pdf_exp.status_code == 200
    assert pdf_exp.content.startswith(b"%PDF-1.")

    # 21. Verify organization isolation with a second organization
    reg_b = client.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": "198.51.100.88"},
        json={
            "email": "e2e_owner@zenith.in",
            "password": "Zenith@2026!",
            "fullName": "Vikram Shah",
            "organizationName": "Zenith Exports",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["accessToken"]
    org_b = reg_b.json()["organizations"][0]["id"]

    assert client.get("/api/v1/invoices", headers=_auth(token_b, org_b, ip)).json()["items"] == []
    assert client.get("/api/v1/history", headers=_auth(token_b, org_b, ip)).json()["items"] == []
    assert client.get(f"/api/v1/invoices/{inv_id}", headers=_auth(token_b, org_a, ip)).status_code == 403
    assert client.get(f"/api/v1/invoices/{inv_id}", headers=_auth(token_b, org_b, ip)).status_code == 404
    assert client.get(f"/api/v1/documents/{inv_id}/download", headers=_auth(token_b, org_b, ip)).status_code == 404
