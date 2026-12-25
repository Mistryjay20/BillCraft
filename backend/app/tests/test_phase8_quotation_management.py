"""PostgreSQL-backed Phase 8 test suite for Quotation Management, Lifecycle, Sharing, Responses, Expiry & Analytics."""

from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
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
    storage_dir = tmp_path / "billcraft-phase8"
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


def _seed_org(client: TestClient, headers: dict[str, str]):
    cust_a = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "customerName": "Ananya Mehta",
            "businessName": "Mehta Precision Works",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "+91 98250 22221",
            "email": "accounts@mehtaprecision.in",
            "gstin": "24AABCM1234F1Z5",
            "billingAddress": "GIDC Phase 2, Vatva, Ahmedabad",
            "state": "Gujarat",
            "pincode": "382445",
        },
    ).json()

    cust_b = client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "customerName": "Vikram Kulkarni",
            "businessName": "Kulkarni Industrial Co",
            "customerType": "Business",
            "gstRegistrationType": "Regular",
            "phone": "+91 98220 33332",
            "email": "procure@kulkarni.in",
            "gstin": "27AAACK9988G1Z9",
            "billingAddress": "MIDC Bhosari, Pune",
            "state": "Maharashtra",
            "pincode": "411026",
        },
    ).json()

    prod = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "productName": "CNC Spindle Assembly",
            "productCode": "CNC-SP-100",
            "itemType": "product",
            "hsnSac": "8466",
            "unit": "Nos",
            "price": 10000,
            "gstRate": 18,
            "category": "Machinery",
        },
    ).json()

    tpls = client.get("/api/v1/templates", headers=headers).json()["items"]
    quo_tpl = next((t for t in tpls if t["documentType"] == "quotation"), None)
    if not quo_tpl:
        quo_tpl = client.post(
            "/api/v1/templates",
            headers=headers,
            json={
                "name": "Phase 8 Quotation Template",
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
        ).json()

    return cust_a, cust_b, prod, quo_tpl


def test_phase8_schema_lifecycle_transitions_history_and_conversion(client: TestClient, pg_engine):
    with pg_engine.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).fetchall()
        }
        assert {"quotation_status_history", "quotation_share_links", "quotation_responses"}.issubset(tables)

    token, org_id = _register(client, "p8_lifecycle@example.com", "Lifecycle Owner", "Lifecycle Engineering Pvt Ltd")
    headers = _auth(token, org_id)
    cust_a, _, prod, quo_tpl = _seed_org(client, headers)

    today = datetime.now(timezone.utc).date()
    valid_future = (today + timedelta(days=20)).isoformat()

    # 1. Create Draft quotation -> initial history recorded
    q_res = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "issueDate": today.isoformat(),
            "validUntil": valid_future,
            "placeOfSupply": "Gujarat",
            "status": "Draft",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 10000, "gstRate": 18}],
        },
    )
    assert q_res.status_code == 201, q_res.text
    quo_id = q_res.json()["id"]

    # 2. Invalid transitions rejected cleanly (409)
    assert client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Rejected"}).status_code == 409
    assert client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Expired"}).status_code == 409

    # 3. Draft -> Sent -> Accepted -> Converted to Invoice
    sent = client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Sent", "reason": "Sent to buyer"})
    assert sent.status_code == 200
    assert sent.json()["status"] == "Sent"

    # Duplicate Sent -> 409
    assert client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Sent"}).status_code == 409

    acc = client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Accepted"})
    assert acc.status_code == 200
    assert acc.json()["status"] == "Accepted"

    # Accepted cannot jump to Rejected (409)
    assert client.post(f"/api/v1/quotations/{quo_id}/transition", headers=headers, json={"status": "Rejected"}).status_code == 409

    conv = client.post(f"/api/v1/quotations/{quo_id}/convert", headers=headers)
    assert conv.status_code == 201, conv.text
    assert conv.json()["quotationStatus"] == "Converted to Invoice"
    inv_id = conv.json()["invoiceId"]

    # Converted quotation is terminal: no duplicate convert, no status change, no cancel, no follow-up
    assert client.post(f"/api/v1/quotations/{quo_id}/convert", headers=headers).status_code == 409
    assert client.post(f"/api/v1/quotations/{quo_id}/cancel", headers=headers, json={"reason": "Late"}).status_code == 409
    assert client.put(f"/api/v1/quotations/{quo_id}/follow-up", headers=headers, json={"followUpNotes": "No"}).status_code == 409

    detail = client.get(f"/api/v1/quotations/{quo_id}", headers=headers).json()
    assert detail["status"] == "Converted to Invoice"
    assert detail["convertedInvoiceId"] == inv_id
    assert detail["sentAt"] is not None
    assert detail["acceptedAt"] is not None
    assert detail["convertedAt"] is not None
    assert detail["allowedNextStatuses"] == []

    # 4. Chronological history recorded all events
    hist = client.get(f"/api/v1/quotations/{quo_id}/history", headers=headers).json()
    events = [h["eventType"] for h in hist["history"]]
    assert "created" in events
    assert "status_changed" in events
    assert "converted_to_invoice" in events

    # 5. Rejected and Cancelled are terminal
    q_rej = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "status": "Sent",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 5000, "gstRate": 18}],
        },
    ).json()
    assert client.post(f"/api/v1/quotations/{q_rej['id']}/transition", headers=headers, json={"status": "Rejected", "reason": "Price too high"}).status_code == 200
    assert client.post(f"/api/v1/quotations/{q_rej['id']}/transition", headers=headers, json={"status": "Accepted"}).status_code == 409
    assert client.post(f"/api/v1/quotations/{q_rej['id']}/convert", headers=headers).status_code == 409

    q_can = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "status": "Draft",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 4000, "gstRate": 18}],
        },
    ).json()
    can_res = client.post(f"/api/v1/quotations/{q_can['id']}/cancel", headers=headers, json={"reason": "Duplicate quote"})
    assert can_res.status_code == 200
    assert can_res.json()["status"] == "Cancelled"
    assert client.post(f"/api/v1/quotations/{q_can['id']}/transition", headers=headers, json={"status": "Sent"}).status_code == 409


def test_public_sharing_pdf_customer_responses_revocation_and_expiry(client: TestClient, pg_engine):
    token, org_id = _register(client, "p8_share@example.com", "Share Owner", "Share Precision Ltd")
    headers = _auth(token, org_id)
    cust_a, _, prod, quo_tpl = _seed_org(client, headers)

    today = datetime.now(timezone.utc).date()
    valid_future = (today + timedelta(days=10)).isoformat()

    # Draft quotation cannot create a public share link
    draft_q = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "status": "Draft",
            "validUntil": valid_future,
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 2, "unitPrice": 10000, "gstRate": 18}],
        },
    ).json()
    assert client.post(f"/api/v1/quotations/{draft_q['id']}/share-links", headers=headers, json={}).status_code == 409

    # Issue quotation -> Sent, then create share link 1
    assert client.post(f"/api/v1/quotations/{draft_q['id']}/transition", headers=headers, json={"status": "Sent"}).status_code == 200
    link1_res = client.post(
        f"/api/v1/quotations/{draft_q['id']}/share-links",
        headers=headers,
        json={"expiresInDays": 14, "allowPdfDownload": True},
    )
    assert link1_res.status_code == 201, link1_res.text
    link1 = link1_res.json()
    raw_token1 = link1["shareToken"]
    assert len(raw_token1) >= 32

    # Verify token is stored hashed in PostgreSQL (never plaintext)
    with pg_engine.connect() as conn:
        row = conn.execute(
            text("SELECT token_hash FROM quotation_share_links WHERE id = :id"),
            {"id": link1["id"]},
        ).fetchone()
        assert row is not None
        assert row[0] == hashlib.sha256(raw_token1.encode()).hexdigest()
        assert row[0] != raw_token1

    # Public GET returns sanitized payload & increments accessCount without accepting quotation
    pub_get = client.get(f"/api/v1/public/quotations/{raw_token1}")
    assert pub_get.status_code == 200, pub_get.text
    pub_data = pub_get.json()
    assert pub_data["quotationNumber"] == draft_q["quotationNumber"]
    assert pub_data["status"] == "Sent"
    assert pub_data["canRespond"] is True
    assert "organizationId" not in pub_data
    assert "followUpNotes" not in pub_data

    # Viewing PDF via share token succeeds & returns valid %PDF binary
    pub_pdf = client.get(f"/api/v1/public/quotations/{raw_token1}/pdf")
    assert pub_pdf.status_code == 200
    assert pub_pdf.headers["content-type"].startswith("application/pdf")
    assert pub_pdf.content[:5] == b"%PDF-"

    # Access count incremented & status still Sent
    links_list = client.get(f"/api/v1/quotations/{draft_q['id']}/share-links", headers=headers).json()["items"]
    assert links_list[0]["accessCount"] == 1
    assert links_list[0]["lastAccessedAt"] is not None
    assert client.get(f"/api/v1/quotations/{draft_q['id']}", headers=headers).json()["status"] == "Sent"

    # Public response: ChangesRequested requires comment (400 if blank)
    assert client.post(
        f"/api/v1/public/quotations/{raw_token1}/respond",
        json={"responseType": "ChangesRequested", "responderName": "Ananya Mehta", "comment": "   "},
    ).status_code == 400

    chg_res = client.post(
        f"/api/v1/public/quotations/{raw_token1}/respond",
        json={
            "responseType": "ChangesRequested",
            "responderName": "Ananya Mehta",
            "responderEmail": "ananya@mehtaprecision.in",
            "comment": "Please extend validity by 15 days.",
        },
    )
    assert chg_res.status_code == 200, chg_res.text
    assert chg_res.json()["status"] == "Sent"
    assert chg_res.json()["customerResponseStatus"] == "ChangesRequested"

    # Duplicate response on the same share link blocked (409)
    assert client.post(
        f"/api/v1/public/quotations/{raw_token1}/respond",
        json={"responseType": "Accepted", "responderName": "Ananya Mehta"},
    ).status_code == 409

    # Create share link 2 -> Customer accepts quotation
    link2 = client.post(
        f"/api/v1/quotations/{draft_q['id']}/share-links",
        headers=headers,
        json={"expiresInDays": 7, "allowPdfDownload": False},
    ).json()
    raw_token2 = link2["shareToken"]

    # PDF download disabled on link2 -> 403
    assert client.get(f"/api/v1/public/quotations/{raw_token2}/pdf").status_code == 403

    acc_res = client.post(
        f"/api/v1/public/quotations/{raw_token2}/respond",
        json={"responseType": "Accepted", "responderName": "Ananya Mehta", "comment": "Approved as discussed"},
    )
    assert acc_res.status_code == 200, acc_res.text
    assert acc_res.json()["status"] == "Accepted"

    # Conflicting response after Accepted on a fresh link3 is blocked (409)
    link3 = client.post(f"/api/v1/quotations/{draft_q['id']}/share-links", headers=headers, json={}).json()
    assert client.post(
        f"/api/v1/public/quotations/{link3['shareToken']}/respond",
        json={"responseType": "Rejected", "responderName": "Ananya Mehta"},
    ).status_code == 409

    # Revoke link3 -> returns 410 Gone on GET & PDF
    rev = client.delete(f"/api/v1/quotations/{draft_q['id']}/share-links/{link3['id']}", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["isRevoked"] is True
    assert client.get(f"/api/v1/public/quotations/{link3['shareToken']}").status_code == 410
    assert client.get(f"/api/v1/public/quotations/{link3['shareToken']}/pdf").status_code == 410

    # Expired share link -> returns 410 Gone
    with pg_engine.begin() as conn:
        conn.execute(
            text("UPDATE quotation_share_links SET expires_at = :past WHERE id = :id"),
            {"past": datetime.now(timezone.utc) - timedelta(hours=2), "id": link2["id"]},
        )
    assert client.get(f"/api/v1/public/quotations/{raw_token2}").status_code == 410

    # Customer Reject flow on a separate Sent quotation
    q2 = client.post(
        "/api/v1/quotations",
        headers=headers,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "status": "Sent",
            "validUntil": valid_future,
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 8000, "gstRate": 18}],
        },
    ).json()
    q2_link = client.post(f"/api/v1/quotations/{q2['id']}/share-links", headers=headers, json={}).json()
    rej_pub = client.post(
        f"/api/v1/public/quotations/{q2_link['shareToken']}/respond",
        json={"responseType": "Rejected", "responderName": "Ananya Mehta", "comment": "Budget deferred"},
    )
    assert rej_pub.status_code == 200
    assert rej_pub.json()["status"] == "Rejected"


def test_expiry_followups_filtering_pagination_analytics_and_rbac(client: TestClient):
    owner_token, org_a = _register(client, "p8_owner@example.com", "Org A Owner", "Analytics & RBAC Co")
    owner_h = _auth(owner_token, org_a)
    cust_a, cust_b, prod, quo_tpl = _seed_org(client, owner_h)

    # Create Staff & Viewer in Org A, and an isolated Org B
    staff_res = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=owner_h,
        json={"email": "p8_staff@example.com", "fullName": "Staff User", "role": "Staff"},
    )
    assert staff_res.status_code == 201
    viewer_res = client.post(
        f"/api/v1/organizations/{org_a}/members",
        headers=owner_h,
        json={"email": "p8_viewer@example.com", "fullName": "Viewer User", "role": "Viewer"},
    )
    assert viewer_res.status_code == 201

    staff_token = client.post("/api/v1/auth/login", json={"email": "p8_staff@example.com", "password": "Member@2026"}).json()["accessToken"]
    viewer_token = client.post("/api/v1/auth/login", json={"email": "p8_viewer@example.com", "password": "Member@2026"}).json()["accessToken"]
    staff_h = _auth(staff_token, org_a)
    viewer_h = _auth(viewer_token, org_a)

    org_b_token, org_b = _register(client, "p8_orgb@example.com", "Org B Owner", "Isolated Org B")
    org_b_h = _auth(org_b_token, org_b)

    today = datetime.now(timezone.utc).date()
    past_date = (today - timedelta(days=5)).isoformat()
    soon_date = (today + timedelta(days=3)).isoformat()
    far_date = (today + timedelta(days=30)).isoformat()

    # Create 4 quotations across statuses, dates & customers:
    # 1) Draft (cust_a, 1000+180=1180)
    q_draft = client.post(
        "/api/v1/quotations",
        headers=owner_h,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "issueDate": (today - timedelta(days=10)).isoformat(),
            "validUntil": far_date,
            "status": "Draft",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 1000, "gstRate": 18}],
        },
    ).json()

    # 2) Sent & Expiring Soon (cust_b, 2000+360=2360) with follow-up due today
    q_soon = client.post(
        "/api/v1/quotations",
        headers=owner_h,
        json={
            "customerId": cust_b["id"],
            "templateId": quo_tpl["id"],
            "issueDate": today.isoformat(),
            "validUntil": soon_date,
            "status": "Sent",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 2000, "gstRate": 18}],
        },
    ).json()

    fu = client.put(
        f"/api/v1/quotations/{q_soon['id']}/follow-up",
        headers=staff_h,
        json={"followUpDate": today.isoformat(), "followUpNotes": "Call buyer before expiry", "markFollowedUp": True},
    )
    assert fu.status_code == 200
    assert fu.json()["followUpCount"] == 1
    assert fu.json()["isFollowUpDue"] is True

    # 3) Sent & Overdue (cust_a, 3000+540=3540)
    q_overdue = client.post(
        "/api/v1/quotations",
        headers=owner_h,
        json={
            "customerId": cust_a["id"],
            "templateId": quo_tpl["id"],
            "issueDate": (today - timedelta(days=20)).isoformat(),
            "validUntil": past_date,
            "status": "Sent",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 3000, "gstRate": 18}],
        },
    ).json()
    overdue_link = client.post(f"/api/v1/quotations/{q_overdue['id']}/share-links", headers=owner_h, json={}).json()

    # Read does NOT silently mutate overdue quotation status, but flags isOverdue=True
    overdue_detail = client.get(f"/api/v1/quotations/{q_overdue['id']}", headers=owner_h).json()
    assert overdue_detail["status"] == "Sent"
    assert overdue_detail["isOverdue"] is True

    # Public response rejected on overdue quotation (409)
    assert client.post(
        f"/api/v1/public/quotations/{overdue_link['shareToken']}/respond",
        json={"responseType": "Accepted", "responderName": "Late Buyer"},
    ).status_code == 409

    # 4) Accepted -> Converted to Invoice (cust_b, 5000+900=5900)
    q_conv = client.post(
        "/api/v1/quotations",
        headers=owner_h,
        json={
            "customerId": cust_b["id"],
            "templateId": quo_tpl["id"],
            "issueDate": today.isoformat(),
            "validUntil": far_date,
            "status": "Accepted",
            "items": [{"productId": prod["id"], "name": prod["productName"], "quantity": 1, "unitPrice": 5000, "gstRate": 18}],
        },
    ).json()
    client.post(f"/api/v1/quotations/{q_conv['id']}/convert", headers=owner_h)

    # Explicit expiry sweep marks overdue Sent quotation as Expired
    sweep = client.post("/api/v1/quotations/process-expired", headers=staff_h)
    assert sweep.status_code == 200
    assert sweep.json()["processedCount"] == 1
    assert q_overdue["id"] in sweep.json()["expiredIds"]

    # Filtering, sorting, and pagination checks
    by_cust_b = client.get(f"/api/v1/quotations?customerId={cust_b['id']}", headers=owner_h).json()
    assert by_cust_b["total"] == 2

    by_expiring = client.get("/api/v1/quotations?expiryFilter=expiring_soon", headers=owner_h).json()
    assert [x["id"] for x in by_expiring["items"]] == [q_soon["id"]]

    by_followup = client.get("/api/v1/quotations?expiryFilter=pending_followup", headers=owner_h).json()
    assert [x["id"] for x in by_followup["items"]] == [q_soon["id"]]

    by_converted = client.get("/api/v1/quotations?status=Converted%20to%20Invoice", headers=owner_h).json()
    assert len(by_converted["items"]) == 1
    assert by_converted["items"][0]["convertedInvoiceNumber"].startswith("INV-")

    paged = client.get("/api/v1/quotations?sortBy=grand_total&sortDir=desc&page=1&pageSize=2", headers=owner_h).json()
    assert paged["total"] == 4
    assert paged["totalPages"] == 2
    assert len(paged["items"]) == 2
    assert paged["items"][0]["grandTotal"] >= paged["items"][1]["grandTotal"]

    # Analytics metrics match DB ground truth
    analytics = client.get("/api/v1/quotations/analytics", headers=owner_h).json()
    assert analytics["totalQuotations"] == 4
    assert analytics["draftCount"] == 1
    assert analytics["sentCount"] == 1
    assert analytics["expiredCount"] == 1
    assert analytics["convertedCount"] == 1
    assert analytics["acceptedCount"] == 1
    assert analytics["issuedDenominator"] == 3  # Sent(1) + Converted(1) + Expired(1)
    assert analytics["acceptanceRate"] == 33.33
    assert analytics["conversionRate"] == 33.33
    assert analytics["quotedValue"] == 11800.0  # 2360 + 3540 + 5900
    assert analytics["convertedValue"] == 5900.0
    assert analytics["expiringSoonCount"] == 1
    assert analytics["pendingFollowUpsCount"] == 1

    # RBAC checks
    assert client.get("/api/v1/quotations", headers=viewer_h).status_code == 200
    assert client.get("/api/v1/quotations/analytics", headers=viewer_h).status_code == 200
    assert client.get(f"/api/v1/quotations/{q_soon['id']}/history", headers=viewer_h).status_code == 200
    assert client.post(f"/api/v1/quotations/{q_draft['id']}/transition", headers=viewer_h, json={"status": "Sent"}).status_code == 403
    assert client.put(f"/api/v1/quotations/{q_soon['id']}/follow-up", headers=viewer_h, json={"followUpNotes": "No"}).status_code == 403
    assert client.post("/api/v1/quotations/process-expired", headers=viewer_h).status_code == 403
    assert client.post(f"/api/v1/quotations/{q_soon['id']}/share-links", headers=viewer_h, json={}).status_code == 403

    # Staff cannot cancel or revoke share links (403); Owner succeeds
    q_soon_link = client.post(f"/api/v1/quotations/{q_soon['id']}/share-links", headers=staff_h, json={}).json()
    assert client.delete(f"/api/v1/quotations/{q_soon['id']}/share-links/{q_soon_link['id']}", headers=staff_h).status_code == 403
    assert client.post(f"/api/v1/quotations/{q_soon['id']}/cancel", headers=staff_h, json={"reason": "No"}).status_code == 403
    assert client.delete(f"/api/v1/quotations/{q_soon['id']}/share-links/{q_soon_link['id']}", headers=owner_h).status_code == 200
    assert client.post(f"/api/v1/quotations/{q_soon['id']}/cancel", headers=owner_h, json={"reason": "Withdrawn"}).status_code == 200

    # Cross-organization isolation
    assert client.get(f"/api/v1/quotations/{q_soon['id']}", headers=org_b_h).status_code == 404
    assert client.get(f"/api/v1/quotations/{q_soon['id']}/history", headers=org_b_h).status_code == 404
    assert client.get(f"/api/v1/quotations/{q_soon['id']}/share-links", headers=org_b_h).status_code == 404
    assert client.put(f"/api/v1/quotations/{q_soon['id']}/follow-up", headers=org_b_h, json={"followUpNotes": "Leak"}).status_code == 404
    assert client.get("/api/v1/quotations/analytics", headers=org_b_h).json()["totalQuotations"] == 0
