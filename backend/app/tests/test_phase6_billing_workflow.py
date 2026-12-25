"""PostgreSQL-backed Phase 6 integration tests for Invoice & Quotation workflows, concurrency, snapshots & RBAC."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import uuid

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
    storage_dir = tmp_path / "billcraft-phase6"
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


def _seed_master_data(client: TestClient, headers: dict[str, str]):
    """Ensures customer, product, and templates exist cleanly for a freshly registered org."""
    cust_res = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "customerName": "Ramesh Shah",
            "businessName": "Shah Textiles Pvt Ltd",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "+91 98250 11111",
            "email": "accounts@shahtextiles.in",
            "gstin": "24AAACS1234A1Z5",
            "billingAddress": "12 Ring Road, Surat",
            "state": "Gujarat",
            "pincode": "395002",
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    customer = cust_res.json()

    prod_res = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "productName": "ERP Annual License",
            "productCode": "ERP-001",
            "hsnSac": "998314",
            "unit": "Nos",
            "price": 1000.0,
            "gstRate": 18.0,
            "taxInclusive": False,
        },
    )
    assert prod_res.status_code == 201, prod_res.text
    product = prod_res.json()

    tpl_list = client.get("/api/v1/templates", headers=headers)
    assert tpl_list.status_code == 200
    templates = tpl_list.json()["items"]
    gst_tpl = next(t for t in templates if t["documentType"] == "gst_invoice")

    non_gst_tpl = next((t for t in templates if t["documentType"] == "non_gst_invoice"), None)
    if not non_gst_tpl:
        r_ng = client.post(
            "/api/v1/templates",
            headers=headers,
            json={
                "name": "Standard Non-GST Bill",
                "documentType": "non_gst_invoice",
                "paperSize": "A4",
                "formFields": [],
                "documentElements": [
                    {"id": "el_hdr", "type": "header", "x": 20, "y": 20, "width": 754, "height": 80, "props": {"content": "{{business_name}} - {{invoice_number}}"}},
                    {"id": "el_tbl", "type": "items_table", "x": 20, "y": 140, "width": 754, "height": 220, "props": {}},
                ],
                "bindings": [],
            },
        )
        assert r_ng.status_code == 201, r_ng.text
        non_gst_tpl = r_ng.json()

    quo_tpl = next((t for t in templates if t["documentType"] == "quotation"), None)
    if not quo_tpl:
        r_q = client.post(
            "/api/v1/templates",
            headers=headers,
            json={
                "name": "Standard Commercial Quotation",
                "documentType": "quotation",
                "paperSize": "A4",
                "formFields": [],
                "documentElements": [
                    {"id": "el_qhdr", "type": "header", "x": 20, "y": 20, "width": 754, "height": 80, "props": {"content": "QUOTATION {{invoice_number}}"}},
                    {"id": "el_qtbl", "type": "items_table", "x": 20, "y": 140, "width": 754, "height": 220, "props": {}},
                ],
                "bindings": [],
            },
        )
        assert r_q.status_code == 201, r_q.text
        quo_tpl = r_q.json()

    return customer, product, gst_tpl, non_gst_tpl, quo_tpl


def test_invoice_4step_draft_edit_issue_payment_and_pdf(client: TestClient):
    token, org_id = _register(client, "p6_inv_flow@example.com", "Owner One", "Phase 6 Flow Co")
    headers = _auth(token, org_id)
    customer, product, gst_tpl, non_gst_tpl, _ = _seed_master_data(client, headers)

    # 1. Create Draft with payment terms, custom fields & document discount
    draft_res = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": gst_tpl["id"],
            "issueDate": "2026-11-01",
            "dueDate": "2026-11-16",
            "paymentTerms": "Net 15",
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "documentDiscountAmount": 100,
            "notes": "Initial draft terms",
            "customFields": {"po_number": "PO-101"},
            "items": [
                {
                    "productId": product["id"],
                    "name": product["productName"],
                    "code": product["productCode"],
                    "hsnSac": product["hsnSac"],
                    "unit": "Nos",
                    "quantity": 2,
                    "unitPrice": 1000,
                    "discountPercent": 10,
                    "gstRate": 18,
                    "taxInclusive": False,
                }
            ],
            "issueImmediately": False,
        },
    )
    assert draft_res.status_code == 201, draft_res.text
    draft = draft_res.json()
    assert draft["status"] == "Draft"
    assert draft["invoiceNumber"].startswith("DRAFT-")

    # 2. Verify GET returns paymentTerms, notes, documentDiscountAmount
    get_res = client.get(f"/api/v1/invoices/{draft['id']}", headers=headers)
    assert get_res.status_code == 200
    detail = get_res.json()
    assert detail["paymentTerms"] == "Net 15"
    assert detail["notes"] == "Initial draft terms"
    assert detail["documentDiscountAmount"] == 100.0

    # 3. Edit Draft -> change payment terms, switch to Non-GST template, verify update succeeds
    upd_res = client.put(
        f"/api/v1/invoices/{draft['id']}",
        headers=headers,
        json={
            "templateId": non_gst_tpl["id"],
            "dueDate": "2026-12-01",
            "paymentTerms": "Net 30",
            "isGst": False,
            "documentDiscountAmount": 0,
            "notes": "Updated Non-GST draft terms",
            "customFields": {},
            "items": [
                {
                    "productId": product["id"],
                    "name": product["productName"],
                    "code": product["productCode"],
                    "hsnSac": product["hsnSac"],
                    "unit": "Nos",
                    "quantity": 3,
                    "unitPrice": 1000,
                    "discountPercent": 0,
                    "gstRate": 0,
                    "taxInclusive": False,
                }
            ],
        },
    )
    assert upd_res.status_code == 200, upd_res.text
    assert upd_res.json()["grandTotal"] == 3000.0

    # 4. Issue Draft -> official number allocated & draft mutations now locked (409)
    issue_res = client.post(f"/api/v1/invoices/{draft['id']}/issue", headers=headers)
    assert issue_res.status_code == 200, issue_res.text
    issued = issue_res.json()
    assert issued["invoiceNumber"].startswith("INV-")
    assert issued["status"] == "Issued"

    assert client.put(f"/api/v1/invoices/{draft['id']}", headers=headers, json={"notes": "Tamper"}).status_code == 409
    assert client.delete(f"/api/v1/invoices/{draft['id']}", headers=headers).status_code == 409
    assert client.post(f"/api/v1/invoices/{draft['id']}/issue", headers=headers).status_code == 409

    # 5. Record partial + full payment
    p1 = client.post(f"/api/v1/invoices/{draft['id']}/payments", headers=headers, json={"amount": 1000})
    assert p1.status_code == 200
    assert p1.json()["status"] == "Partially Paid"

    p2 = client.post(f"/api/v1/invoices/{draft['id']}/payments", headers=headers, json={"amount": 2000})
    assert p2.status_code == 200
    assert p2.json()["status"] == "Paid"

    # 6. Generate & download PDF via Playwright
    gen_res = client.post("/api/v1/documents/" + draft["id"] + "/generate", headers=headers, json={"kind": "invoice"})
    assert gen_res.status_code in (200, 201), gen_res.text
    dl_res = client.get(f"/api/v1/documents/{draft['id']}/download?kind=invoice", headers=headers)
    assert dl_res.status_code == 200
    assert dl_res.content[:4] == b"%PDF"


def test_tax_calculations_intra_inter_and_inclusive(client: TestClient):
    token, org_id = _register(client, "p6_tax@example.com", "Tax Owner", "Tax Precision Co")
    headers = _auth(token, org_id)

    # Intra-state Gujarat -> CGST + SGST
    intra = client.post(
        "/api/v1/tax/calculate",
        headers=headers,
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat",
            "documentDiscountAmount": 0,
            "items": [
                {"name": "Item A", "quantity": 1, "unitPrice": 1000, "discountPercent": 0, "gstRate": 18, "taxInclusive": False}
            ],
        },
    ).json()
    assert intra["supplyType"] == "intra_state"
    assert intra["cgstTotal"] == 90.0
    assert intra["sgstTotal"] == 90.0
    assert intra["igstTotal"] == 0.0
    assert intra["grandTotal"] == 1180.0

    # Inter-state Maharashtra -> IGST
    inter = client.post(
        "/api/v1/tax/calculate",
        headers=headers,
        json={
            "isGst": True,
            "placeOfSupply": "Maharashtra",
            "documentDiscountAmount": 0,
            "items": [
                {"name": "Item A", "quantity": 1, "unitPrice": 1000, "discountPercent": 0, "gstRate": 18, "taxInclusive": False}
            ],
        },
    ).json()
    assert inter["supplyType"] == "inter_state"
    assert inter["cgstTotal"] == 0.0
    assert inter["sgstTotal"] == 0.0
    assert inter["igstTotal"] == 180.0
    assert inter["grandTotal"] == 1180.0

    # Tax inclusive 1180 @ 18% -> taxable 1000, tax 180, grandTotal 1180
    incl = client.post(
        "/api/v1/tax/calculate",
        headers=headers,
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat",
            "documentDiscountAmount": 0,
            "items": [
                {"name": "Item B", "quantity": 1, "unitPrice": 1180, "discountPercent": 0, "gstRate": 18, "taxInclusive": True}
            ],
        },
    ).json()
    assert incl["taxableTotal"] == 1000.0
    assert incl["totalTax"] == 180.0
    assert incl["grandTotal"] == 1180.0


def test_draft_deletion_and_idempotency_deduplication(client: TestClient):
    token, org_id = _register(client, "p6_idem@example.com", "Idem Owner", "Idempotency Corp")
    headers = _auth(token, org_id)
    customer, product, gst_tpl, _, quo_tpl = _seed_master_data(client, headers)

    req_key = str(uuid.uuid4())
    inv_payload = {
        "customerId": customer["id"],
        "templateId": gst_tpl["id"],
        "placeOfSupply": "Gujarat",
        "isGst": True,
        "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        "clientRequestId": req_key,
    }
    first = client.post("/api/v1/invoices", headers={**headers, "X-Idempotency-Key": req_key}, json=inv_payload)
    second = client.post("/api/v1/invoices", headers={**headers, "X-Idempotency-Key": req_key}, json=inv_payload)
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert second.json().get("deduplicated") is True

    # Delete that draft invoice cleanly
    del_inv = client.delete(f"/api/v1/invoices/{first.json()['id']}", headers=headers)
    assert del_inv.status_code == 200
    assert del_inv.json()["deleted"] is True
    assert client.get(f"/api/v1/invoices/{first.json()['id']}", headers=headers).status_code == 404

    # Quotation idempotency + Draft delete
    q_key = str(uuid.uuid4())
    q_payload = {
        "customerId": customer["id"],
        "templateId": quo_tpl["id"],
        "placeOfSupply": "Gujarat",
        "status": "Draft",
        "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        "clientRequestId": q_key,
    }
    q1 = client.post("/api/v1/quotations", headers={**headers, "X-Idempotency-Key": q_key}, json=q_payload)
    q2 = client.post("/api/v1/quotations", headers={**headers, "X-Idempotency-Key": q_key}, json=q_payload)
    assert q1.status_code == 201 and q2.status_code == 201
    assert q1.json()["id"] == q2.json()["id"]
    assert q2.json().get("deduplicated") is True

    del_q = client.delete(f"/api/v1/quotations/{q1.json()['id']}", headers=headers)
    assert del_q.status_code == 200
    assert del_q.json()["deleted"] is True


def test_quotation_draft_edit_issue_convert_and_pdf(client: TestClient):
    token, org_id = _register(client, "p6_quo@example.com", "Quo Owner", "Quotation Flow Ltd")
    headers = _auth(token, org_id)
    customer, product, _, _, quo_tpl = _seed_master_data(client, headers)

    # Create Draft quotation
    create_q = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": quo_tpl["id"],
            "issueDate": "2026-11-05",
            "validUntil": "2026-11-20",
            "paymentTerms": "Net 15",
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "status": "Draft",
            "notes": "Draft quotation terms",
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 2, "unitPrice": 1500, "gstRate": 18}],
        },
    )
    assert create_q.status_code == 201, create_q.text
    quo = create_q.json()
    assert quo["status"] == "Draft"
    assert quo["quotationNumber"].startswith("QUO-")

    # Edit Draft quotation
    edit_q = client.put(
        f"/api/v1/quotations/{quo['id']}",
        headers=headers,
        json={
            "validUntil": "2026-12-05",
            "paymentTerms": "Net 30",
            "notes": "Revised commercial quote",
            "documentDiscountAmount": 200,
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 3, "unitPrice": 1000, "gstRate": 18}],
        },
    )
    assert edit_q.status_code == 200, edit_q.text
    assert edit_q.json()["grandTotal"] == 3304.0  # (3000 - 200) * 1.18 = 3304

    # Issue -> Sent, then cannot delete
    sent_q = client.post(f"/api/v1/quotations/{quo['id']}/issue", headers=headers, json={"status": "Sent"})
    assert sent_q.status_code == 200
    assert sent_q.json()["status"] == "Sent"
    assert client.delete(f"/api/v1/quotations/{quo['id']}", headers=headers).status_code == 409
    assert client.put(f"/api/v1/quotations/{quo['id']}", headers=headers, json={"notes": "Edit sent"}).status_code == 409

    # PDF generation for quotation
    q_pdf_gen = client.post(f"/api/v1/documents/{quo['id']}/generate", headers=headers, json={"kind": "quotation"})
    assert q_pdf_gen.status_code in (200, 201), q_pdf_gen.text
    q_pdf_dl = client.get(f"/api/v1/documents/{quo['id']}/download?kind=quotation", headers=headers)
    assert q_pdf_dl.status_code == 200 and q_pdf_dl.content[:4] == b"%PDF"

    # Mark Accepted -> Convert to Official Invoice
    acc_q = client.post(f"/api/v1/quotations/{quo['id']}/issue", headers=headers, json={"status": "Accepted"})
    assert acc_q.status_code == 200
    conv_res = client.post(f"/api/v1/quotations/{quo['id']}/convert", headers=headers)
    assert conv_res.status_code == 201, conv_res.text
    converted = conv_res.json()
    assert converted["invoiceNumber"].startswith("INV-")

    # Second conversion rejected cleanly (409)
    assert client.post(f"/api/v1/quotations/{quo['id']}/convert", headers=headers).status_code == 409

    # Traceability verified on both documents
    inv_detail = client.get(f"/api/v1/invoices/{converted['invoiceId']}", headers=headers).json()
    assert inv_detail["sourceQuotationId"] == quo["id"]
    assert inv_detail["sourceQuotationNumber"] == quo["quotationNumber"]
    assert inv_detail["grandTotal"] == 3304.0

    quo_detail = client.get(f"/api/v1/quotations/{quo['id']}", headers=headers).json()
    assert quo_detail["convertedInvoiceId"] == converted["invoiceId"]
    assert quo_detail["convertedInvoiceNumber"] == converted["invoiceNumber"]


def test_concurrent_issue_and_conversion_locking(client: TestClient):
    token, org_id = _register(client, "p6_conc@example.com", "Conc Owner", "Concurrency Test Co")
    headers = _auth(token, org_id)
    customer, product, gst_tpl, _, quo_tpl = _seed_master_data(client, headers)

    # Create 2 Draft invoices and issue them concurrently -> sequential numbers with zero collisions
    draft_ids = []
    for _ in range(2):
        r = client.post(
            "/api/v1/invoices",
            headers=headers,
            json={
                "customerId": customer["id"],
                "templateId": gst_tpl["id"],
                "placeOfSupply": "Gujarat",
                "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
            },
        )
        assert r.status_code == 201
        draft_ids.append(r.json()["id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(client.post, f"/api/v1/invoices/{did}/issue", headers=headers) for did in draft_ids]
        responses = [f.result() for f in futs]

    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    nums = sorted(r.json()["invoiceNumber"] for r in responses)
    assert len(set(nums)) == 2

    # Concurrent double-issue on the SAME draft -> only 1 succeeds, 1 returns 409
    same_draft = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": gst_tpl["id"],
            "placeOfSupply": "Gujarat",
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        },
    ).json()["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(client.post, f"/api/v1/invoices/{same_draft}/issue", headers=headers) for _ in range(2)]
        same_res = [f.result() for f in futs]

    codes = sorted(r.status_code for r in same_res)
    assert codes == [200, 409]

    # Concurrent double-convert on the SAME quotation -> only 1 succeeds, 1 returns 409
    q_id = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": quo_tpl["id"],
            "placeOfSupply": "Gujarat",
            "status": "Accepted",
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 700, "gstRate": 18}],
        },
    ).json()["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(client.post, f"/api/v1/quotations/{q_id}/convert", headers=headers) for _ in range(2)]
        conv_res = [f.result() for f in futs]

    assert sorted(r.status_code for r in conv_res) == [201, 409]


def test_historical_snapshot_immutability_and_rbac_and_org_isolation(client: TestClient):
    token_a, org_a = _register(client, "p6_snap_a@example.com", "Owner A", "Snapshot Org A")
    headers_a = _auth(token_a, org_a)
    customer, product, gst_tpl, _, _ = _seed_master_data(client, headers_a)

    # Create & immediately issue an invoice
    inv = client.post(
        "/api/v1/invoices",
        headers=headers_a,
        json={
            "customerId": customer["id"],
            "templateId": gst_tpl["id"],
            "placeOfSupply": "Gujarat",
            "isGst": True,
            "issueImmediately": True,
            "items": [
                {
                    "productId": product["id"],
                    "name": product["productName"],
                    "code": product["productCode"],
                    "hsnSac": product["hsnSac"],
                    "quantity": 1,
                    "unitPrice": product["price"],
                    "gstRate": product["gstRate"],
                }
            ],
        },
    ).json()

    # Mutate Business Profile, Customer, Product, and Template after issuing
    client.put(
        f"/api/v1/organizations/{org_a}/settings",
        headers=headers_a,
        json={"businessProfile": {"businessName": "MUTATED BIZ NAME", "legalName": "MUTATED LEGAL NAME"}},
    )
    client.put(
        f"/api/v1/customers/{customer['id']}",
        headers=headers_a,
        json={"businessName": "MUTATED CUSTOMER NAME"},
    )
    client.put(
        f"/api/v1/products/{product['id']}",
        headers=headers_a,
        json={"productName": "MUTATED PRODUCT", "price": 99999},
    )
    tpl_detail = client.get(f"/api/v1/templates/{gst_tpl['id']}", headers=headers_a).json()
    client.put(
        f"/api/v1/templates/{gst_tpl['id']}",
        headers=headers_a,
        json={"name": "Mutated Template Name", "description": "v2", "formFields": tpl_detail["formFields"]},
    )

    # Historical invoice still shows original snapshot values
    hist = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers_a).json()
    assert hist["snapshot"]["business"]["businessName"] == "Snapshot Org A"
    assert hist["snapshot"]["customer"]["customerName"] == "Shah Textiles Pvt Ltd"
    assert hist["snapshot"]["items"][0]["name"] == "ERP Annual License"
    assert hist["grandTotal"] == 1180.0

    # Organization isolation: Org B cannot read, edit, delete, or issue Org A's invoice
    token_b, org_b = _register(client, "p6_snap_b@example.com", "Owner B", "Isolated Org B")
    headers_b = _auth(token_b, org_b)
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/invoices/{inv['id']}", headers=headers_b).status_code == 404

    # RBAC: Viewer user cannot create/update/delete/issue/convert documents, but can read
    viewer_invite = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=headers_a,
        json={"fullName": "Audit Viewer", "email": "p6_viewer@example.com", "role": "Viewer", "password": "Password@123"},
    )
    assert viewer_invite.status_code == 201, viewer_invite.text
    v_login = client.post("/api/v1/auth/login", json={"email": "p6_viewer@example.com", "password": "Password@123"}).json()
    v_headers = _auth(v_login["accessToken"], org_a)

    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=v_headers).status_code == 200
    assert (
        client.post(
            "/api/v1/invoices",
            headers=v_headers,
            json={
                "customerId": customer["id"],
                "templateId": gst_tpl["id"],
                "items": [{"name": "Blocked", "quantity": 1, "unitPrice": 100, "gstRate": 18}],
            },
        ).status_code
        == 403
    )
    assert client.post(f"/api/v1/invoices/{inv['id']}/payments", headers=v_headers, json={"amount": 100}).status_code == 403
    assert client.delete(f"/api/v1/invoices/{inv['id']}", headers=v_headers).status_code == 403


def test_archived_guards_template_validation_and_nongst_quotation_conversion(client: TestClient):
    token, org_id = _register(client, "p6_guard@example.com", "Guard Owner", "Guard Rails Co")
    headers = _auth(token, org_id)
    customer, product, gst_tpl, non_gst_tpl, quo_tpl = _seed_master_data(client, headers)

    # Quotation template cannot be used for creating an invoice
    bad_tpl_res = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": quo_tpl["id"],
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 1, "unitPrice": 500, "gstRate": 18}],
        },
    )
    assert bad_tpl_res.status_code == 400

    # Non-GST quotation conversion selects non_gst_invoice template & preserves isGst=False
    ng_quo = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": quo_tpl["id"],
            "placeOfSupply": "Gujarat",
            "isGst": False,
            "status": "Accepted",
            "items": [{"productId": product["id"], "name": product["productName"], "quantity": 2, "unitPrice": 500, "gstRate": 0}],
        },
    )
    assert ng_quo.status_code == 201, ng_quo.text
    conv_ng = client.post(f"/api/v1/quotations/{ng_quo.json()['id']}/convert", headers=headers)
    assert conv_ng.status_code == 201, conv_ng.text
    conv_inv = client.get(f"/api/v1/invoices/{conv_ng.json()['invoiceId']}", headers=headers).json()
    assert conv_inv["isGst"] is False
    assert conv_inv["templateId"] == non_gst_tpl["id"]
    assert conv_inv["grandTotal"] == 1000.0

    # Archived customer rejected cleanly
    client.delete(f"/api/v1/customers/{customer['id']}", headers=headers)
    arch_cust_res = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": customer["id"],
            "templateId": gst_tpl["id"],
            "items": [{"name": "Blocked", "quantity": 1, "unitPrice": 100, "gstRate": 18}],
        },
    )
    assert arch_cust_res.status_code == 400

    # Archived template rejected cleanly (link an invoice first so DELETE archives instead of hard-deleting)
    c2 = client.post(
        "/api/v1/customers",
        headers=headers,
        json={"customerName": "Fresh Customer", "phone": "+91 98250 99999", "state": "Gujarat"},
    ).json()
    hist_inv = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": c2["id"],
            "templateId": gst_tpl["id"],
            "items": [{"name": "Prior Bill", "quantity": 1, "unitPrice": 100, "gstRate": 18}],
        },
    )
    assert hist_inv.status_code == 201
    arch_del_res = client.delete(f"/api/v1/templates/{gst_tpl['id']}", headers=headers)
    assert arch_del_res.status_code == 200
    assert arch_del_res.json().get("archived") is True

    arch_tpl_res = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customerId": c2["id"],
            "templateId": gst_tpl["id"],
            "items": [{"name": "Blocked", "quantity": 1, "unitPrice": 100, "gstRate": 18}],
        },
    )
    assert arch_tpl_res.status_code == 400

