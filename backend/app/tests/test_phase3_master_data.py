"""PostgreSQL-backed Phase 3 integration test suite for Master Data Management."""

import os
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


def test_phase3_business_profile_and_organization_settings(client: TestClient):
    token, org_id = _register(client, "owner_p3@example.com", "Owner P3", "Mehta Textiles")
    hdrs = _auth(token, org_id)

    # 1. Invalid GSTIN format -> 400
    bad_gstin = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"gstin": "INVALID-GSTIN", "state": "Gujarat"},
    )
    assert bad_gstin.status_code == 400

    # 2. GSTIN state-code mismatch -> 400 (27 Maharashtra prefix when state is Gujarat 24)
    mismatch_state = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"gstin": "27AABCM1234A1Z5", "state": "Gujarat"},
    )
    assert mismatch_state.status_code == 400

    # 3. Invalid PAN & PAN-GSTIN mismatch -> 400
    bad_pan = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"pan": "BADPAN"},
    )
    assert bad_pan.status_code == 400

    mismatch_pan = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"state": "Gujarat", "gstin": "24AABCM1234A1Z5", "pan": "ZZZZZ9999Z"},
    )
    assert mismatch_pan.status_code == 400

    # 4. Invalid PIN code -> 400
    bad_pin = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"pincode": "012345"},
    )
    assert bad_pin.status_code == 400

    # 5. Valid comprehensive Business Profile update
    bp_res = client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={
            "legalName": "Mehta Textiles Private Limited",
            "tradeName": "Mehta Textiles",
            "businessType": "Private Limited",
            "gstin": "24AABCM1234A1Z5",
            "pan": "AABCM1234A",
            "state": "Gujarat",
            "city": "Surat",
            "pincode": "395002",
            "email": "billing@mehtatextiles.in",
            "phone": "+91 98250 55443",
            "website": "https://mehtatextiles.in",
            "defaultPlaceOfSupply": "Gujarat",
            "bankDetails": "HDFC Bank A/C 50200099887766 IFSC HDFC0000123",
            "upiId": "mehtatextiles@hdfcbank",
            "authorizedSignatoryName": "Rajesh Mehta",
            "authorizedSignatoryDesignation": "Managing Director",
            "defaultTerms": "Goods once sold will not be taken back.",
        },
    )
    assert bp_res.status_code == 200, bp_res.text
    bp = bp_res.json()
    assert bp["legalName"] == "Mehta Textiles Private Limited"
    assert bp["tradeName"] == "Mehta Textiles"
    assert bp["stateCode"] == "24"
    assert bp["pan"] == "AABCM1234A"
    assert bp["authorizedSignatoryName"] == "Rajesh Mehta"

    # 6. Organization Settings & Numbering customization (start number + padding)
    set_res = client.put(
        f"/api/v1/organizations/{org_id}/settings",
        headers=hdrs,
        json={
            "settings": {
                "organizationName": "Mehta Textiles HQ",
                "currency": "INR",
                "invoicePrefix": "MTINV",
                "invoiceStartNumber": 105,
                "invoicePadding": 5,
                "quotationPrefix": "MTQT",
                "quotationStartNumber": 50,
                "quotationPadding": 4,
                "fiscalYearLabel": "26-27",
                "defaultPaymentTerms": "Net 30",
                "defaultPaymentTermsDays": 30,
                "defaultGstEnabled": True,
                "defaultGstRate": 12,
                "taxInclusiveDefault": False,
                "roundOffEnabled": True,
                "showBankDetails": True,
                "showUpiQr": False,
                "showSignature": True,
                "defaultDocumentNotes": "Payment within 30 days.",
            }
        },
    )
    assert set_res.status_code == 200, set_res.text
    s_body = set_res.json()
    assert s_body["organization"]["name"] == "Mehta Textiles HQ"
    assert s_body["settings"]["nextInvoicePreview"] == "MTINV-26-27-00105"
    assert s_body["settings"]["nextQuotationPreview"] == "MTQT-26-27-0050"
    assert s_body["settings"]["defaultPaymentTermsDays"] == 30
    assert s_body["settings"]["showUpiQr"] is False


def test_phase3_customers_addresses_deletion_and_products_categories(client: TestClient):
    token, org_id = _register(client, "catalog_p3@example.com", "Catalog Owner", "Apex Trading")
    hdrs = _auth(token, org_id)

    # 1. Create customer with multiple addresses
    cust_res = client.post(
        "/api/v1/customers",
        headers=hdrs,
        json={
            "customerName": "Rohan Shah",
            "businessName": "Shah Distributors LLP",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "+91 98791 11223",
            "alternatePhone": "+91 98791 00001",
            "email": "accounts@shahdist.in",
            "gstin": "27AAACS4421B1Z9",
            "state": "Maharashtra",
            "pincode": "400001",
            "notes": "Preferred logistics: BlueDart",
            "addresses": [
                {
                    "addressType": "Billing",
                    "label": "Mumbai HO",
                    "line1": "101 Nariman Point",
                    "city": "Mumbai",
                    "state": "Maharashtra",
                    "pincode": "400021",
                    "isDefault": True,
                },
                {
                    "addressType": "Warehouse",
                    "label": "Bhiwandi Depot",
                    "line1": "Plot 12 Logistics Park",
                    "city": "Thane",
                    "state": "Maharashtra",
                    "pincode": "421302",
                    "isDefault": False,
                },
            ],
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    cust = cust_res.json()
    assert cust["stateCode"] == "27"
    assert cust["pan"] == "AAACS4421B"
    assert len(cust["addresses"]) == 2

    # 2. Sub-resource address add/update/delete
    add_addr = client.post(
        f"/api/v1/customers/{cust['id']}/addresses",
        headers=hdrs,
        json={
            "addressType": "Shipping",
            "label": "Pune Branch",
            "line1": "77 MG Road",
            "city": "Pune",
            "state": "Maharashtra",
            "pincode": "411001",
            "isDefault": False,
        },
    )
    assert add_addr.status_code == 201
    addr_id = add_addr.json()["id"]

    upd_addr = client.put(
        f"/api/v1/customers/{cust['id']}/addresses/{addr_id}",
        headers=hdrs,
        json={
            "addressType": "Shipping",
            "label": "Pune Central Branch",
            "line1": "78 MG Road",
            "city": "Pune",
            "state": "Maharashtra",
            "pincode": "411001",
            "isDefault": True,
        },
    )
    assert upd_addr.status_code == 200
    assert upd_addr.json()["label"] == "Pune Central Branch"

    del_addr = client.delete(f"/api/v1/customers/{cust['id']}/addresses/{addr_id}", headers=hdrs)
    assert del_addr.status_code == 200

    # 3. Category CRUD + Rename propagation + Delete reassignment
    cat_res = client.post(
        "/api/v1/categories",
        headers=hdrs,
        json={"name": "IT Consulting", "description": "Managed IT & advisory"},
    )
    assert cat_res.status_code == 201, cat_res.text
    cat_id = cat_res.json()["id"]

    # Invalid GST rate (15%) rejected -> 400
    bad_prod = client.post(
        "/api/v1/products",
        headers=hdrs,
        json={
            "itemType": "service",
            "productName": "Bad Tax Service",
            "productCode": "SRV-BAD-01",
            "price": 5000,
            "gstRate": 15,
        },
    )
    assert bad_prod.status_code == 400

    # Create Service item with 18% GST & SAC code
    srv_res = client.post(
        "/api/v1/products",
        headers=hdrs,
        json={
            "itemType": "service",
            "productName": "ERP Implementation",
            "productCode": "SRV-ERP-01",
            "hsnSac": "998314",
            "unit": "Hrs",
            "price": 2500,
            "purchasePrice": 1200,
            "gstRate": 18,
            "category": "IT Consulting",
            "taxInclusive": False,
        },
    )
    assert srv_res.status_code == 201, srv_res.text
    srv = srv_res.json()
    assert srv["itemType"] == "service"
    assert srv["purchasePrice"] == 1200.0

    # Rename category -> linked product reflects new category name
    ren_cat = client.put(
        f"/api/v1/categories/{cat_id}",
        headers=hdrs,
        json={"name": "Cloud & IT Services"},
    )
    assert ren_cat.status_code == 200
    assert ren_cat.json()["productCount"] == 1

    prods_filtered = client.get(
        "/api/v1/products?itemType=service&category=Cloud+%26+IT+Services",
        headers=hdrs,
    )
    assert prods_filtered.status_code == 200
    assert len(prods_filtered.json()["items"]) == 1

    # Delete category -> linked product reassigned to General
    del_cat = client.delete(f"/api/v1/categories/{cat_id}", headers=hdrs)
    assert del_cat.status_code == 200
    assert del_cat.json()["reassignedTo"] == "General"

    # 4. Reference integrity: create & issue an invoice using customer & product, then verify permanent deletion is blocked (409)
    tpl_list = client.get("/api/v1/templates", headers=hdrs).json()["items"]
    gst_tpl = next(t for t in tpl_list if t["documentType"] == "gst_invoice")

    # Customize invoice numbering to assert prefix/startNumber/padding allocation
    client.put(
        f"/api/v1/organizations/{org_id}/settings",
        headers=hdrs,
        json={
            "settings": {
                "invoicePrefix": "APX",
                "invoiceStartNumber": 42,
                "invoicePadding": 5,
                "fiscalYearLabel": "2026",
            }
        },
    )

    inv_res = client.post(
        "/api/v1/invoices",
        headers=hdrs,
        json={
            "customerId": cust["id"],
            "templateId": gst_tpl["id"],
            "placeOfSupply": "Maharashtra",
            "isGst": True,
            "items": [
                {
                    "productId": srv["id"],
                    "name": srv["productName"],
                    "code": srv["productCode"],
                    "hsnSac": srv["hsnSac"],
                    "unit": srv["unit"],
                    "quantity": 4,
                    "unitPrice": srv["price"],
                    "discountPercent": 0,
                    "gstRate": srv["gstRate"],
                    "taxInclusive": False,
                }
            ],
            "issueImmediately": True,
        },
    )
    assert inv_res.status_code == 201, inv_res.text
    inv = inv_res.json()
    assert inv["invoiceNumber"] == "APX-2026-00042"
    assert inv["snapshot"]["totals"]["igstTotal"] == 1800.0  # Inter-state Gujarat -> Maharashtra (18% of 10,000)
    assert inv["grandTotal"] == 11800.0

    # Permanent delete customer & product must be blocked with 409 Conflict
    del_cust_perm = client.delete(f"/api/v1/customers/{cust['id']}?permanent=true", headers=hdrs)
    assert del_cust_perm.status_code == 409

    del_prod_perm = client.delete(f"/api/v1/products/{srv['id']}?permanent=true", headers=hdrs)
    assert del_prod_perm.status_code == 409

    # Archiving & restoring works cleanly
    arch_cust = client.delete(f"/api/v1/customers/{cust['id']}", headers=hdrs)
    assert arch_cust.status_code == 200
    assert len(client.get("/api/v1/customers?status=Active", headers=hdrs).json()["items"]) == 0
    assert len(client.get("/api/v1/customers?status=Archived&includeArchived=true", headers=hdrs).json()["items"]) == 1

    # Unreferenced customer can be permanently deleted
    temp_cust = client.post(
        "/api/v1/customers",
        headers=hdrs,
        json={"customerName": "Disposable Buyer", "customerType": "Individual", "phone": "9999988888", "state": "Gujarat"},
    ).json()
    assert client.delete(f"/api/v1/customers/{temp_cust['id']}?permanent=true", headers=hdrs).status_code == 200

    # 5. Historical Snapshot Preservation: modify customer, product, and business profile after invoice issued
    client.put(
        f"/api/v1/customers/{cust['id']}",
        headers=hdrs,
        json={"isArchived": False, "businessName": "Shah Renamed Future Corp", "gstin": "27AAACS9999B1Z1"},
    )
    client.put(
        f"/api/v1/products/{srv['id']}",
        headers=hdrs,
        json={"productName": "Renamed Service", "price": 9999, "gstRate": 28},
    )
    client.put(
        f"/api/v1/organizations/{org_id}/business-profile",
        headers=hdrs,
        json={"businessName": "Future Renamed Org", "legalName": "Future Renamed Org Pvt Ltd"},
    )

    fetched_inv = client.get(f"/api/v1/invoices/{inv['id']}", headers=hdrs).json()
    assert fetched_inv["snapshot"]["customer"]["customerName"] == "Shah Distributors LLP"
    assert fetched_inv["snapshot"]["customer"]["gstin"] == "27AAACS4421B1Z9"
    assert fetched_inv["snapshot"]["business"]["businessName"] == "Apex Trading"
    assert fetched_inv["snapshot"]["items"][0]["name"] == "ERP Implementation"
    assert fetched_inv["snapshot"]["items"][0]["unitPrice"] == 2500.0


def test_phase3_tax_config_rbac_and_cross_org_isolation(client: TestClient):
    owner_tok, org_a = _register(client, "owner_a_p3@example.com", "Owner A", "Alpha Corp")
    other_tok, org_b = _register(client, "owner_b_p3@example.com", "Owner B", "Beta Corp")

    # 1. GET /tax/config & standard vs invalid rate calculation
    tax_cfg = client.get("/api/v1/tax/config", headers=_auth(owner_tok, org_a))
    assert tax_cfg.status_code == 200
    cfg_json = tax_cfg.json()
    assert 0.25 in cfg_json["standardRates"]
    assert 3 in cfg_json["standardRates"]
    assert len(cfg_json["states"]) == 37

    invalid_calc = client.post(
        "/api/v1/tax/calculate",
        headers=_auth(owner_tok, org_a),
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat",
            "items": [{"name": "Item", "quantity": 1, "unitPrice": 1000, "gstRate": 99}],
        },
    )
    assert invalid_calc.status_code == 400

    valid_calc = client.post(
        "/api/v1/tax/calculate",
        headers=_auth(owner_tok, org_a),
        json={
            "isGst": True,
            "placeOfSupply": "Gujarat",
            "items": [{"name": "Gold Ring", "quantity": 1, "unitPrice": 10000, "gstRate": 3, "taxInclusive": False}],
        },
    )
    assert valid_calc.status_code == 200
    assert valid_calc.json()["cgstTotal"] == 150.0
    assert valid_calc.json()["sgstTotal"] == 150.0

    # 2. Invite Staff & Viewer to test RBAC on Phase 3 endpoints
    staff_inv = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth(owner_tok, org_a),
        json={"email": "staff_p3@example.com", "fullName": "Staff User", "role": "Staff", "password": "Password@123"},
    )
    assert staff_inv.status_code == 201
    viewer_inv = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=_auth(owner_tok, org_a),
        json={"email": "viewer_p3@example.com", "fullName": "Viewer User", "role": "Viewer", "password": "Password@123"},
    )
    assert viewer_inv.status_code == 201

    staff_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "staff_p3@example.com", "password": "Password@123"},
    ).json()["accessToken"]
    viewer_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer_p3@example.com", "password": "Password@123"},
    ).json()["accessToken"]

    # Staff cannot modify business profile / settings / delete categories -> 403
    assert (
        client.put(
            f"/api/v1/organizations/{org_a}/business-profile",
            headers=_auth(staff_tok, org_a),
            json={"tradeName": "Blocked"},
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/organizations/{org_a}/settings",
            headers=_auth(staff_tok, org_a),
            json={"settings": {"invoicePrefix": "HACK"}},
        ).status_code
        == 403
    )

    # Staff CAN create customer & category; Viewer CANNOT
    assert (
        client.post(
            "/api/v1/customers",
            headers=_auth(viewer_tok, org_a),
            json={"customerName": "Blocked Viewer", "phone": "9000011111", "state": "Gujarat"},
        ).status_code
        == 403
    )
    staff_cust = client.post(
        "/api/v1/customers",
        headers=_auth(staff_tok, org_a),
        json={"customerName": "Staff Added Client", "phone": "9000011111", "state": "Gujarat"},
    )
    assert staff_cust.status_code == 201
    staff_cust_id = staff_cust.json()["id"]

    # 3. Cross-Organization Isolation -> 403
    assert client.get(f"/api/v1/organizations/{org_a}/business-profile", headers=_auth(other_tok, org_a)).status_code == 403
    assert client.get(f"/api/v1/customers/{staff_cust_id}", headers=_auth(other_tok, org_b)).status_code == 404
    assert client.get("/api/v1/tax/config", headers=_auth(other_tok, org_a)).status_code == 403
