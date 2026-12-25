"""PostgreSQL-backed Phase 9 integration tests: Unified History, Customer Ledger, Payment Tracking/Reversal, Reports, Sharing History, Exports, RBAC & Org Isolation."""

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
    storage_dir = tmp_path / "billcraft-phase9"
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
        json={
            "email": email,
            "password": "Password123!",
            "fullName": full_name,
            "organizationName": org_name,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return body["accessToken"], body["organizations"][0]["id"]


def _seed_org_master_data(client: TestClient, token: str, org_id: str) -> tuple[str, str, str]:
    tpl_res = client.get("/api/v1/templates", headers=_auth(token, org_id))
    assert tpl_res.status_code == 200
    items = tpl_res.json()["items"]
    inv_tpl = next((t for t in items if t["documentType"] in ("invoice", "tax_invoice")), items[0])
    tpl_id = inv_tpl["id"]

    cust_res = client.post(
        "/api/v1/customers",
        headers=_auth(token, org_id),
        json={
            "customerName": "Rohan Sharma",
            "businessName": "Shree Ganesh Enterprises — ₹",
            "phone": "+91 98989 11223",
            "email": "accounts@ganesh.in",
            "state": "Gujarat",
            "billingAddress": "42 Ring Road, Surat",
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    cust_id = cust_res.json()["id"]

    prod_res = client.post(
        "/api/v1/products",
        headers=_auth(token, org_id),
        json={
            "itemType": "product",
            "productName": "Industrial Thermal Printer",
            "productCode": "ITP-900",
            "hsnSac": "8443",
            "unit": "Nos",
            "price": 1000.0,
            "gstRate": 18,
            "category": "Hardware",
        },
    )
    assert prod_res.status_code == 201, prod_res.text
    prod_id = prod_res.json()["id"]

    return tpl_id, cust_id, prod_id


def test_phase9_payments_history_reports_sharing_and_exports(client: TestClient):
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    yesterday_iso = (today - timedelta(days=2)).isoformat()
    last_month_iso = (today.replace(day=1) - timedelta(days=5)).isoformat()
    future_iso = (today + timedelta(days=15)).isoformat()

    owner_token, org_a = _register(client, "owner9@alpha.in", "Alpha Owner", "Alpha Billing Pvt Ltd")
    staff_res = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth(owner_token, org_a),
        json={
            "fullName": "Alpha Staff",
            "email": "staff9@alpha.in",
            "password": "Password123!",
            "role": "Staff",
        },
    )
    assert staff_res.status_code == 201, staff_res.text
    staff_login = client.post(
        "/api/v1/auth/login",
        json={"email": "staff9@alpha.in", "password": "Password123!"},
    )
    staff_token = staff_login.json()["accessToken"]

    tpl_id, cust_id, prod_id = _seed_org_master_data(client, owner_token, org_a)

    # 1. Create & Issue Invoice #1 (Grand total: 1180.00, due in future)
    inv1 = client.post(
        "/api/v1/invoices",
        headers=_auth(owner_token, org_a),
        json={
            "customerId": cust_id,
            "templateId": tpl_id,
            "issueDate": last_month_iso,
            "dueDate": future_iso,
            "issueImmediately": True,
            "items": [
                {
                    "productId": prod_id,
                    "name": "Industrial Thermal Printer",
                    "hsnSac": "8443",
                    "quantity": 1,
                    "unitPrice": 1000,
                    "gstRate": 18,
                }
            ],
        },
    )
    assert inv1.status_code == 201, inv1.text
    inv1_id = inv1.json()["id"]
    inv1_snapshot_before = inv1.json()["snapshot"]

    # Partial payment #1 on today_iso (different month from issueDate!)
    p1 = client.post(
        f"/api/v1/invoices/{inv1_id}/payments",
        headers=_auth(staff_token, org_a),
        json={
            "amount": 500.0,
            "paymentDate": today_iso,
            "paymentMethod": "UPI",
            "referenceNumber": "UTR-9001",
            "notes": "First installment",
        },
    )
    assert p1.status_code == 200, p1.text
    assert p1.json()["status"] == "Partially Paid"
    assert p1.json()["outstandingBalance"] == 680.0
    p1_id = p1.json()["payment"]["id"]

    # Overpayment strictly rejected
    over_res = client.post(
        f"/api/v1/invoices/{inv1_id}/payments",
        headers=_auth(owner_token, org_a),
        json={"amount": 700.0, "paymentMethod": "Cash"},
    )
    assert over_res.status_code == 400

    # Final payment #2 -> Paid
    p2 = client.post(
        f"/api/v1/invoices/{inv1_id}/payments",
        headers=_auth(owner_token, org_a),
        json={
            "amount": 680.0,
            "paymentDate": today_iso,
            "paymentMethod": "Bank Transfer",
            "referenceNumber": "NEFT-9002",
        },
    )
    assert p2.status_code == 200, p2.text
    assert p2.json()["status"] == "Paid"
    assert p2.json()["outstandingBalance"] == 0.0
    p2_id = p2.json()["payment"]["id"]

    # Payment list endpoint
    plist = client.get(f"/api/v1/invoices/{inv1_id}/payments", headers=_auth(owner_token, org_a))
    assert plist.status_code == 200
    assert len(plist.json()["items"]) == 2

    # RBAC: Staff cannot reverse payment (403); Owner can (200)
    assert (
        client.post(
            f"/api/v1/invoices/{inv1_id}/payments/{p2_id}/reverse",
            headers=_auth(staff_token, org_a),
            json={"reason": "Staff attempt"},
        ).status_code
        == 403
    )
    rev_res = client.post(
        f"/api/v1/invoices/{inv1_id}/payments/{p2_id}/reverse",
        headers=_auth(owner_token, org_a),
        json={"reason": "Cheque returned"},
    )
    assert rev_res.status_code == 200, rev_res.text
    assert rev_res.json()["amountPaid"] == 500.0
    assert rev_res.json()["status"] == "Partially Paid"
    assert rev_res.json()["outstandingBalance"] == 680.0

    # Duplicate reversal rejected (409)
    assert (
        client.post(
            f"/api/v1/invoices/{inv1_id}/payments/{p2_id}/reverse",
            headers=_auth(owner_token, org_a),
            json={"reason": "Again"},
        ).status_code
        == 409
    )

    # Verify snapshot_json and grandTotal of issued invoice remain immutable after payments/reversal
    inv1_detail = client.get(f"/api/v1/invoices/{inv1_id}", headers=_auth(owner_token, org_a)).json()
    assert inv1_detail["grandTotal"] == 1180.0
    assert inv1_detail["snapshot"] == inv1_snapshot_before
    assert any(p["id"] == p2_id and p["status"] == "Reversed" for p in inv1_detail["payments"])
    assert any(p["id"] == p1_id and p["status"] == "Posted" for p in inv1_detail["payments"])

    # 2. Create & Issue Invoice #2 with past dueDate -> dynamically Overdue (₹2360.00)
    inv2 = client.post(
        "/api/v1/invoices",
        headers=_auth(owner_token, org_a),
        json={
            "customerId": cust_id,
            "templateId": tpl_id,
            "issueDate": yesterday_iso,
            "dueDate": yesterday_iso,
            "issueImmediately": True,
            "items": [
                {
                    "productId": prod_id,
                    "name": "Industrial Thermal Printer",
                    "hsnSac": "8443",
                    "quantity": 2,
                    "unitPrice": 1000,
                    "gstRate": 18,
                }
            ],
        },
    )
    assert inv2.status_code == 201
    inv2_id = inv2.json()["id"]

    # Create Draft Invoice #3 (must NOT inflate invoiced sales)
    inv3_draft = client.post(
        "/api/v1/invoices",
        headers=_auth(owner_token, org_a),
        json={
            "customerId": cust_id,
            "templateId": tpl_id,
            "issueDate": today_iso,
            "issueImmediately": False,
            "items": [
                {
                    "productId": prod_id,
                    "name": "Industrial Thermal Printer",
                    "hsnSac": "8443",
                    "quantity": 5,
                    "unitPrice": 1000,
                    "gstRate": 18,
                }
            ],
        },
    )
    assert inv3_draft.status_code == 201
    # Payment on Draft rejected (409)
    assert (
        client.post(
            f"/api/v1/invoices/{inv3_draft.json()['id']}/payments",
            headers=_auth(owner_token, org_a),
            json={"amount": 100.0},
        ).status_code
        == 409
    )

    # 3. Create Quotation -> Sent -> Public Share Link -> Customer Access -> Accepted -> Converted to Invoice #4
    quo_tpl_res = client.get("/api/v1/templates?documentType=quotation", headers=_auth(owner_token, org_a))
    quo_tpl_items = quo_tpl_res.json()["items"]
    if quo_tpl_items:
        quo_tpl_id = quo_tpl_items[0]["id"]
    else:
        quo_tpl_create = client.post(
            "/api/v1/templates",
            headers=_auth(owner_token, org_a),
            json={
                "name": "Phase 9 Quotation Template",
                "documentType": "quotation",
                "paperConfig": {"size": "A4", "widthMm": 210, "heightMm": 297},
                "formFields": [],
                "documentElements": [
                    {"id": "q-h", "type": "business_name", "x": 12, "y": 12, "width": 100, "height": 10, "content": "{{business_name}}", "page": 1},
                    {"id": "q-t", "type": "product_table", "x": 12, "y": 35, "width": 186, "height": 90, "page": 1},
                    {"id": "q-g", "type": "grand_total", "x": 130, "y": 140, "width": 68, "height": 12, "content": "Total: {{grand_total}}", "page": 1},
                ],
                "bindings": [],
            },
        )
        assert quo_tpl_create.status_code == 201, quo_tpl_create.text
        quo_tpl_id = quo_tpl_create.json()["id"]
    quo1 = client.post(
        "/api/v1/quotations",
        headers=_auth(owner_token, org_a),
        json={
            "customerId": cust_id,
            "templateId": quo_tpl_id,
            "issueDate": today_iso,
            "validUntil": future_iso,
            "items": [
                {
                    "productId": prod_id,
                    "name": "Industrial Thermal Printer",
                    "hsnSac": "8443",
                    "quantity": 1,
                    "unitPrice": 1000,
                    "gstRate": 18,
                }
            ],
        },
    )
    assert quo1.status_code == 201
    quo1_id = quo1.json()["id"]
    assert client.post(f"/api/v1/quotations/{quo1_id}/issue", headers=_auth(owner_token, org_a), json={"status": "Sent"}).status_code == 200

    # Create public share link, visit publicly, then revoke
    sl_res = client.post(
        f"/api/v1/quotations/{quo1_id}/share-links",
        headers=_auth(owner_token, org_a),
        json={"expiresInDays": 7, "allowPdfDownload": True},
    )
    assert sl_res.status_code == 201
    raw_share_token = sl_res.json()["shareToken"]
    share_link_id = sl_res.json()["id"]
    assert client.get(f"/api/v1/public/quotations/{raw_share_token}").status_code == 200
    assert (
        client.delete(
            f"/api/v1/quotations/{quo1_id}/share-links/{share_link_id}",
            headers=_auth(owner_token, org_a),
        ).status_code
        == 200
    )

    # Accept & Convert Quotation -> Invoice
    assert client.post(f"/api/v1/quotations/{quo1_id}/issue", headers=_auth(owner_token, org_a), json={"status": "Accepted"}).status_code == 200
    conv = client.post(f"/api/v1/quotations/{quo1_id}/convert", headers=_auth(owner_token, org_a))
    assert conv.status_code == 201
    inv4_id = conv.json()["invoiceId"]

    # Share Invoice #2 via WhatsApp
    wa_res = client.post(
        f"/api/v1/documents/{inv2_id}/share",
        headers=_auth(owner_token, org_a),
        json={"kind": "invoice"},
    )
    assert wa_res.status_code == 200

    # 4. Verify Unified History filters, amount range, sort, and pagination
    hist_overdue = client.get("/api/v1/history?status=Overdue", headers=_auth(owner_token, org_a)).json()
    assert len(hist_overdue["items"]) == 1
    assert hist_overdue["items"][0]["id"] == inv2_id

    hist_conv = client.get("/api/v1/history?type=converted", headers=_auth(owner_token, org_a)).json()
    assert len(hist_conv["items"]) == 1
    assert hist_conv["items"][0]["convertedInvoiceId"] == inv4_id

    hist_amt = client.get(
        "/api/v1/history?type=invoices&minAmount=2000&maxAmount=3000&sortBy=amount&sortDir=asc",
        headers=_auth(owner_token, org_a),
    ).json()
    assert len(hist_amt["items"]) == 1
    assert hist_amt["items"][0]["id"] == inv2_id

    hist_p1 = client.get("/api/v1/history?page=1&pageSize=2", headers=_auth(owner_token, org_a)).json()
    hist_p2 = client.get("/api/v1/history?page=2&pageSize=2", headers=_auth(owner_token, org_a)).json()
    assert len(hist_p1["items"]) == 2
    assert hist_p1["pagination"]["total"] == 5  # 4 invoices + 1 quotation
    assert hist_p1["pagination"]["totalPages"] == 3
    assert hist_p1["items"][0]["id"] != hist_p2["items"][0]["id"]

    # 5. Verify Customer Transaction History Ledger
    cust_docs = client.get(f"/api/v1/customers/{cust_id}/documents", headers=_auth(owner_token, org_a)).json()
    # Issued invoices: inv1 (1180, paid 500), inv2 (2360, overdue, paid 0), inv4 (1180, paid 0); inv3 is Draft (excluded)
    assert cust_docs["summary"]["totalInvoicedAmount"] == 4720.0
    assert cust_docs["summary"]["totalPaidAmount"] == 500.0
    assert cust_docs["summary"]["outstandingBalance"] == 4220.0
    assert cust_docs["summary"]["overdueBalance"] == 2360.0
    assert cust_docs["summary"]["overdueInvoiceCount"] == 1
    assert cust_docs["summary"]["draftInvoiceCount"] == 1
    assert cust_docs["summary"]["convertedQuotationCount"] == 1
    assert cust_docs["summary"]["lastTransactionDate"] == today_iso
    assert len(cust_docs["payments"]) == 2  # 1 Posted + 1 Reversed

    # 6. Verify Sales Report distinguishes Invoiced vs Collected & breaks down by Category/Product/Customer
    sales_today = client.get(
        f"/api/v1/reports/sales?from={today_iso}&to={today_iso}",
        headers=_auth(owner_token, org_a),
    ).json()
    # Only inv4 (1180) was issued today (inv1 was last_month_iso, inv2 was yesterday_iso), while 500 was collected today!
    assert sales_today["summary"]["invoicedGrandTotal"] == 1180.0
    assert sales_today["summary"]["collectedAmount"] == 500.0

    sales_all = client.get("/api/v1/reports/sales", headers=_auth(owner_token, org_a)).json()
    assert sales_all["summary"]["invoicedGrandTotal"] == 4720.0
    assert sales_all["summary"]["collectedAmount"] == 500.0
    assert sales_all["salesByCategory"][0]["categoryName"] == "Hardware"
    assert sales_all["salesByProduct"][0]["productName"] == "Industrial Thermal Printer"

    # 7. Verify Invoice, Quotation & GST Management Reports
    inv_rep = client.get("/api/v1/reports/invoices", headers=_auth(owner_token, org_a)).json()
    assert inv_rep["summary"]["draftCount"] == 1
    assert inv_rep["summary"]["partiallyPaidCount"] == 1
    assert inv_rep["summary"]["overdueCount"] == 1
    assert inv_rep["summary"]["overdueAmount"] == 2360.0
    assert inv_rep["summary"]["outstandingAmount"] == 4220.0

    quo_rep = client.get("/api/v1/reports/quotations", headers=_auth(owner_token, org_a)).json()
    assert quo_rep["summary"]["convertedCount"] == 1
    assert quo_rep["summary"]["conversionRate"] == 100.0

    gst_rep = client.get("/api/v1/reports/gst", headers=_auth(owner_token, org_a)).json()
    assert gst_rep["isStatutoryReturn"] is False
    assert "Not a statutory" in gst_rep["disclaimer"]
    assert gst_rep["totals"]["gstInvoiceCount"] == 3
    assert gst_rep["totals"]["taxableValue"] == 4000.0
    assert gst_rep["totals"]["totalTax"] == 720.0
    assert gst_rep["rateSummary"][0]["gstRate"] == 18.0
    assert gst_rep["hsnSummary"][0]["hsnSac"] == "8443"

    # 8. Verify Dashboard with Date Range Filter
    dash_all = client.get("/api/v1/reports/dashboard", headers=_auth(owner_token, org_a)).json()
    assert dash_all["stats"]["totalInvoicedAmount"] == 4720.0
    assert dash_all["stats"]["totalCollectedAmount"] == 500.0
    assert dash_all["stats"]["outstandingBalance"] == 4220.0
    assert dash_all["stats"]["overdueBalance"] == 2360.0
    assert dash_all["stats"]["quotationConversionRate"] == 100.0

    dash_today = client.get(
        f"/api/v1/reports/dashboard?from={today_iso}&to={today_iso}",
        headers=_auth(owner_token, org_a),
    ).json()
    assert dash_today["stats"]["totalInvoicedAmount"] == 1180.0
    assert dash_today["stats"]["totalCollectedAmount"] == 500.0

    # 9. Verify Unified Sharing History (no raw token leak!)
    sh_res = client.get("/api/v1/sharing-history", headers=_auth(owner_token, org_a)).json()
    assert sh_res["summary"]["totalShares"] == 2
    assert sh_res["summary"]["publicLinkCount"] == 1
    assert sh_res["summary"]["whatsappCount"] == 1
    assert sh_res["summary"]["revokedLinkCount"] == 1
    assert sh_res["summary"]["totalAccessCount"] == 1
    serialized_str = str(sh_res)
    assert raw_share_token not in serialized_str

    # 10. Verify Server-Side Exports (CSV, Excel, PDF) honor filters & Unicode
    csv_res = client.get(
        "/api/v1/reports/export?reportType=history&format=csv&status=Overdue",
        headers=_auth(owner_token, org_a),
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_rows = list(csv.reader(io.StringIO(csv_res.content.decode("utf-8-sig"))))
    assert len(csv_rows) == 2  # header + 1 Overdue invoice
    assert "Shree Ganesh Enterprises — ₹" in csv_rows[1]
    assert "2360.00" in csv_rows[1]

    xlsx_res = client.get(
        "/api/v1/reports/export?reportType=gst&format=xlsx",
        headers=_auth(owner_token, org_a),
    )
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    assert "GST Management Summary Report" in wb.sheetnames
    assert "HSN-SAC Summary" in wb.sheetnames

    pdf_res = client.get(
        "/api/v1/reports/export?reportType=sales&format=pdf",
        headers=_auth(owner_token, org_a),
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.")

    # 11. Cross-Organization Isolation
    owner_b_token, org_b = _register(client, "owner9@beta.in", "Beta Owner", "Beta Trading")
    assert client.get("/api/v1/history", headers=_auth(owner_b_token, org_b)).json()["items"] == []
    assert client.get("/api/v1/sharing-history", headers=_auth(owner_b_token, org_b)).json()["items"] == []
    assert client.get("/api/v1/reports/sales", headers=_auth(owner_b_token, org_b)).json()["summary"]["invoicedGrandTotal"] == 0.0
    assert client.get(f"/api/v1/customers/{cust_id}/documents", headers=_auth(owner_b_token, org_b)).status_code == 404
    assert client.get(f"/api/v1/invoices/{inv1_id}/payments", headers=_auth(owner_b_token, org_b)).status_code == 404
