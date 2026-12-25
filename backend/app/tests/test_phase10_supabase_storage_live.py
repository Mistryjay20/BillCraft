"""Phase 10 — Step 4B: Live Supabase Storage Integration Test Suite.

Exercises real FastAPI endpoints + real Supabase PostgreSQL + real private
Supabase Storage bucket (`billcraft-documents`) using strictly temporary test
organizations and temporary test files, with guaranteed cleanup in `finally`.

Opt-in via environment variable `RUN_LIVE_SUPABASE_STORAGE_TESTS=1` so offline
unit-test runs never trigger live network calls.
"""

import base64
from datetime import datetime, timezone
import os
from pathlib import Path
import struct
import uuid
import zlib

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import SessionLocal, build_engine_kwargs
from app.core.logging_config import redact_sensitive_text
from app.core.rls import set_rls_context
from app.main import app as fastapi_app
from app.models.entities import DocumentFile
from app.services import document_service
from app.storage.driver import SupabaseStorageDriver, normalize_storage_key

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_SUPABASE_STORAGE_TESTS") != "1",
    reason="Live Supabase Storage integration tests run only when RUN_LIVE_SUPABASE_STORAGE_TESTS=1.",
)


def _make_valid_png(width: int = 2, height: int = 2, rgb: tuple[int, int, int] = (37, 99, 235)) -> bytes:
    """Build a minimal, standards-compliant PNG image binary in memory."""

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    row = b"\x00" + bytes(rgb) * width
    idat = _chunk(b"IDAT", zlib.compress(row * height))
    iend = _chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


def _auth_headers(token: str, org_id: str | None = None, ip: str = "198.51.100.42") -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Forwarded-For": ip,
    }
    if org_id is not None:
        headers["X-Organization-Id"] = org_id
    return headers


def _cleanup_temporary_orgs_and_users(org_ids: list[str], user_ids: list[str]) -> None:
    """Delete ONLY the temporary test orgs and users created by this test run via admin role."""
    if not org_ids and not user_ids:
        return
    mig_url, mig_kwargs = build_engine_kwargs(settings, for_migrations=True)
    mig_kwargs["poolclass"] = NullPool
    admin_engine = create_engine(mig_url, **mig_kwargs)
    try:
        with admin_engine.begin() as conn:
            if org_ids:
                org_uuids = [uuid.UUID(oid) for oid in org_ids]
                # Remove child rows scoped strictly to the temporary test org IDs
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
        admin_engine.dispose()


def test_step4b_live_supabase_storage_end_to_end():
    assert settings.ENVIRONMENT != "production", "Refusing to run live test when ENVIRONMENT=production"
    assert settings.STORAGE_DRIVER == "supabase", "Expected STORAGE_DRIVER=supabase in backend/.env"
    assert settings.SUPABASE_STORAGE_BUCKET == "billcraft-documents"

    document_service.reset_storage_cache()
    storage = document_service.get_storage()
    assert isinstance(storage, SupabaseStorageDriver)

    run_tag = uuid.uuid4().hex[:10]
    created_org_ids: list[str] = []
    created_user_ids: list[str] = []
    created_storage_keys: list[str] = []

    try:
        with TestClient(fastapi_app) as tc:
            # --- 0. Confirm live private bucket health ---
            hs = tc.get("/api/v1/health/storage")
            assert hs.status_code == 200, hs.text
            assert hs.json() == {"status": "ok", "driver": "supabase", "detail": "ok"}

            hr = tc.get("/api/v1/health/ready")
            assert hr.status_code == 200, hr.text
            assert hr.json()["status"] == "ready"

            # --- Register Temporary Test Organizations A & B ---
            reg_a = tc.post(
                "/api/v1/auth/register",
                headers={"X-Forwarded-For": "198.51.100.11"},
                json={
                    "email": f"step4b-orga-{run_tag}@example.test",
                    "password": "TempTestPassword#2026",
                    "fullName": "Step4B Owner A",
                    "organizationName": f"Step4B Temp Org A {run_tag}",
                },
            )
            assert reg_a.status_code == 201, reg_a.text
            tok_a = reg_a.json()["accessToken"]
            org_a = reg_a.json()["organizations"][0]["id"]
            created_org_ids.append(org_a)
            created_user_ids.append(reg_a.json()["user"]["id"])

            reg_b = tc.post(
                "/api/v1/auth/register",
                headers={"X-Forwarded-For": "198.51.100.12"},
                json={
                    "email": f"step4b-orgb-{run_tag}@example.test",
                    "password": "TempTestPassword#2026",
                    "fullName": "Step4B Owner B",
                    "organizationName": f"Step4B Temp Org B {run_tag}",
                },
            )
            assert reg_b.status_code == 201, reg_b.text
            tok_b = reg_b.json()["accessToken"]
            org_b = reg_b.json()["organizations"][0]["id"]
            created_org_ids.append(org_b)
            created_user_ids.append(reg_b.json()["user"]["id"])

            hdr_a = _auth_headers(tok_a, org_a, ip="198.51.100.21")
            hdr_b = _auth_headers(tok_b, org_b, ip="198.51.100.22")

            # =====================================================================
            # 1. UPLOAD TESTING (Attachment, Signature, Generated Invoice PDF)
            # =====================================================================
            png_a = _make_valid_png(4, 4, (37, 99, 235))
            png_b = _make_valid_png(4, 4, (16, 185, 129))
            sig_png = _make_valid_png(6, 3, (17, 24, 39))

            # 1A. Customer attachment upload (Org A & Org B)
            up_a = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_a,
                files={"file": ("customer-po-attachment.png", png_a, "image/png")},
            )
            assert up_a.status_code == 201, up_a.text
            att_a_id = up_a.json()["fileId"]

            up_b = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_b,
                files={"file": ("orgb-attachment.png", png_b, "image/png")},
            )
            assert up_b.status_code == 201, up_b.text
            att_b_id = up_b.json()["fileId"]

            # 1B. Signature upload (Org A via base64 data URI)
            sig_data_url = f"data:image/png;base64,{base64.b64encode(sig_png).decode('ascii')}"
            up_sig = tc.post(
                "/api/v1/files/signature",
                headers=hdr_a,
                json={"dataUrl": sig_data_url, "fileName": "owner-signature.png"},
            )
            assert up_sig.status_code == 201, up_sig.text
            sig_a_id = up_sig.json()["fileId"]

            # 1C. Generated document/PDF upload (Org A: temp customer -> invoice -> Playwright PDF -> Supabase)
            tpl_res = tc.get("/api/v1/templates", headers=hdr_a)
            assert tpl_res.status_code == 200, tpl_res.text
            tpl_payload = tpl_res.json()
            tpl_list = tpl_payload.get("items", tpl_payload) if isinstance(tpl_payload, dict) else tpl_payload
            template_id = tpl_list[0]["id"]

            cust_res = tc.post(
                "/api/v1/customers",
                headers=hdr_a,
                json={
                    "customerName": f"Temp Test Buyer {run_tag}",
                    "email": f"buyer-{run_tag}@example.test",
                    "phone": "9999900001",
                    "state": "Gujarat",
                    "stateCode": "24",
                },
            )
            assert cust_res.status_code == 201, cust_res.text
            customer_id = cust_res.json()["id"]

            today_iso = datetime.now(timezone.utc).date().isoformat()
            inv_res = tc.post(
                "/api/v1/invoices",
                headers=hdr_a,
                json={
                    "templateId": template_id,
                    "customerId": customer_id,
                    "issueDate": today_iso,
                    "dueDate": today_iso,
                    "placeOfSupply": "Gujarat",
                    "isGst": True,
                    "issueImmediately": True,
                    "items": [
                        {
                            "name": "Step 4B Verification Service",
                            "hsnSac": "998314",
                            "quantity": 1,
                            "unit": "Nos",
                            "unitPrice": 1000,
                            "gstRate": 18,
                            "discountPercent": 0,
                        }
                    ],
                },
            )
            assert inv_res.status_code == 201, inv_res.text
            invoice_id = inv_res.json()["id"]

            gen_pdf = tc.post(
                f"/api/v1/documents/{invoice_id}/generate",
                headers=hdr_a,
                json={"kind": "invoice"},
            )
            assert gen_pdf.status_code == 201, gen_pdf.text
            pdf_file_id = gen_pdf.json()["fileId"]
            assert gen_pdf.json()["sizeBytes"] > 500

            # Inspect DB DocumentFile records under tenant RLS & verify exact org-scoped keys exist in real Supabase Storage
            with SessionLocal() as db:
                set_rls_context(db, org_id=org_a, user_id=reg_a.json()["user"]["id"], mode="tenant")
                rec_att_a = db.get(DocumentFile, uuid.UUID(att_a_id))
                rec_sig_a = db.get(DocumentFile, uuid.UUID(sig_a_id))
                rec_pdf_a = db.get(DocumentFile, uuid.UUID(pdf_file_id))
                # Under Org A RLS context, Org B's DocumentFile is invisible
                assert db.get(DocumentFile, uuid.UUID(att_b_id)) is None
                assert rec_att_a and rec_att_a.storage_driver == "supabase"
                assert rec_att_a.storage_key == f"attachments/{org_a}/{att_a_id}/customer-po-attachment.png"
                assert rec_sig_a and rec_sig_a.storage_driver == "supabase"
                assert rec_sig_a.storage_key == f"attachments/{org_a}/{sig_a_id}/owner-signature.png"
                assert rec_pdf_a and rec_pdf_a.storage_driver == "supabase"
                assert rec_pdf_a.storage_key.startswith(f"documents/{org_a}/invoices/")
                assert rec_pdf_a.storage_key.endswith(".pdf")

                att_a_key = rec_att_a.storage_key
                sig_a_key = rec_sig_a.storage_key
                pdf_a_key = rec_pdf_a.storage_key

            with SessionLocal() as db:
                set_rls_context(db, org_id=org_b, user_id=reg_b.json()["user"]["id"], mode="tenant")
                rec_att_b = db.get(DocumentFile, uuid.UUID(att_b_id))
                assert db.get(DocumentFile, uuid.UUID(att_a_id)) is None
                assert rec_att_b and rec_att_b.storage_driver == "supabase"
                assert rec_att_b.storage_key == f"attachments/{org_b}/{att_b_id}/orgb-attachment.png"
                att_b_key = rec_att_b.storage_key

            created_storage_keys.extend([att_a_key, att_b_key, sig_a_key, pdf_a_key])

            for key in created_storage_keys:
                assert storage.exists(key) is True, f"Expected key in Supabase Storage: {key}"

            # =====================================================================
            # 2. DOWNLOAD TESTING & PRIVATE PUBLIC-URL BLOCKING
            # =====================================================================
            dl_att_a = tc.get(f"/api/v1/files/{att_a_id}", headers=hdr_a)
            assert dl_att_a.status_code == 200
            assert dl_att_a.content == png_a
            assert dl_att_a.headers.get("x-content-type-options") == "nosniff"

            dl_sig_a = tc.get(f"/api/v1/files/{sig_a_id}", headers=hdr_a)
            assert dl_sig_a.status_code == 200
            assert dl_sig_a.content == sig_png

            dl_att_b = tc.get(f"/api/v1/files/{att_b_id}", headers=hdr_b)
            assert dl_att_b.status_code == 200
            assert dl_att_b.content == png_b

            dl_pdf_a = tc.get(f"/api/v1/documents/{invoice_id}/download?kind=invoice", headers=hdr_a)
            assert dl_pdf_a.status_code == 200
            assert dl_pdf_a.content.startswith(b"%PDF-")
            assert dl_pdf_a.headers.get("x-content-type-options") == "nosniff"
            assert dl_pdf_a.headers.get("cache-control") == "no-store"
            assert dl_pdf_a.content == storage.read_bytes(pdf_a_key)

            # Verify direct public URL and unauthenticated Supabase Storage URLs are BLOCKED
            pub_url = f"{settings.SUPABASE_URL}/storage/v1/object/public/{settings.SUPABASE_STORAGE_BUCKET}/{att_a_key}"
            raw_unauth_url = f"{settings.SUPABASE_URL}/storage/v1/object/{settings.SUPABASE_STORAGE_BUCKET}/{att_a_key}"
            with httpx.Client(timeout=15.0) as anon_http:
                r_pub = anon_http.get(pub_url)
                assert r_pub.status_code in (400, 401, 403, 404), f"Public URL unexpectedly accessible: {r_pub.status_code}"
                assert png_a not in r_pub.content

                r_unauth = anon_http.get(raw_unauth_url)
                assert r_unauth.status_code in (400, 401, 403, 404), f"Unauth object URL accessible: {r_unauth.status_code}"
                assert png_a not in r_unauth.content

            # =====================================================================
            # 3. ORGANIZATION ISOLATION (Zero Storage Reads on Unauthorized Calls)
            # =====================================================================
            read_spy_calls: list[str] = []
            orig_read = storage.read_bytes

            def _spied_read(key: str) -> bytes | None:
                read_spy_calls.append(key)
                return orig_read(key)

            storage.read_bytes = _spied_read  # type: ignore[method-assign]
            try:
                # Org A tries to download Org B's attachment -> 404 + ZERO Supabase reads
                cross_ab = tc.get(f"/api/v1/files/{att_b_id}", headers=hdr_a)
                assert cross_ab.status_code == 404
                assert read_spy_calls == []

                # Org B tries to download Org A's attachment -> 404 + ZERO Supabase reads
                cross_ba = tc.get(f"/api/v1/files/{att_a_id}", headers=hdr_b)
                assert cross_ba.status_code == 404
                assert read_spy_calls == []

                # Org B tries to download Org A's invoice PDF -> 404 + ZERO Supabase reads
                cross_pdf = tc.get(f"/api/v1/documents/{invoice_id}/download?kind=invoice", headers=hdr_b)
                assert cross_pdf.status_code == 404
                assert read_spy_calls == []

                # Org B spoofs X-Organization-Id=Org A -> 403 + ZERO Supabase reads
                spoof_org = tc.get(f"/api/v1/files/{att_a_id}", headers=_auth_headers(tok_b, org_a, ip="198.51.100.23"))
                assert spoof_org.status_code == 403
                assert read_spy_calls == []

                # Unauthenticated FastAPI file & document requests -> 401 + ZERO Supabase reads
                no_auth_file = tc.get(f"/api/v1/files/{att_a_id}")
                assert no_auth_file.status_code == 401
                no_auth_doc = tc.get(f"/api/v1/documents/{invoice_id}/download")
                assert no_auth_doc.status_code == 401
                assert read_spy_calls == []
            finally:
                storage.read_bytes = orig_read  # type: ignore[method-assign]

            # =====================================================================
            # 5. ERROR HANDLING (Missing, Invalid Types, Size Limits, Bad Org, API/Timeout)
            # =====================================================================
            # Missing file via FastAPI & direct driver
            missing_res = tc.get(f"/api/v1/files/{uuid.uuid4()}", headers=hdr_a)
            assert missing_res.status_code == 404
            assert storage.read_bytes(f"attachments/{org_a}/does-not-exist-{run_tag}.png") is None

            # Invalid file extension / MIME
            bad_ext = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_a,
                files={"file": ("malware.exe", b"MZ\x90\x00fake", "application/x-msdownload")},
            )
            assert bad_ext.status_code == 400

            # Spoofed magic bytes (declares PNG, contains plain text)
            bad_magic = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_a,
                files={"file": ("fake.png", b"not-a-real-png-header", "image/png")},
            )
            assert bad_magic.status_code == 400

            # Unsafe script payload inside .txt
            bad_script = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_a,
                files={"file": ("notes.txt", b"hello <script>alert(1)</script>", "text/plain")},
            )
            assert bad_script.status_code == 400

            # Oversized attachment (> 5 MB) -> HTTP 413
            oversized_png = _make_valid_png(2, 2) + (b"\x00" * (5 * 1024 * 1024 + 1024))
            over_att = tc.post(
                "/api/v1/files/upload?purpose=form_upload",
                headers=hdr_a,
                files={"file": ("too-large.png", oversized_png, "image/png")},
            )
            assert over_att.status_code == 413

            # Oversized signature (> 2 MB) -> HTTP 413
            oversized_sig = _make_valid_png(2, 2) + (b"\x00" * (2 * 1024 * 1024 + 1024))
            over_sig = tc.post(
                "/api/v1/files/upload?purpose=signature",
                headers=hdr_a,
                files={"file": ("too-large-sig.png", oversized_sig, "image/png")},
            )
            assert over_sig.status_code == 413

            # Malformed X-Organization-Id -> HTTP 400
            bad_org = tc.get(f"/api/v1/files/{att_a_id}", headers=_auth_headers(tok_a, "not-a-uuid", ip="198.51.100.24"))
            assert bad_org.status_code == 400

            # Storage API 500 error & timeout handling (via mocked transport so secret is never leaked)
            timeout_client = httpx.Client(
                transport=httpx.MockTransport(lambda _req: (_ for _ in ()).throw(httpx.ReadTimeout("simulated timeout")))
            )
            timeout_driver = SupabaseStorageDriver(
                supabase_url="https://demo.supabase.co",
                service_role_key="sb_secret_dummy_timeout_key_xyz",
                bucket="billcraft-documents",
                client=timeout_client,
            )
            with pytest.raises(RuntimeError, match="timed out") as t_exc:
                timeout_driver.save_bytes("attachments/test/t.png", png_a, "image/png")
            assert "sb_secret_dummy_timeout_key_xyz" not in str(t_exc.value)
            ok_t, detail_t = timeout_driver.check_health()
            assert ok_t is False and "timed out" in detail_t.lower()

            err500_client = httpx.Client(
                transport=httpx.MockTransport(lambda _req: httpx.Response(500, json={"error": "internal"}))
            )
            err500_driver = SupabaseStorageDriver(
                supabase_url="https://demo.supabase.co",
                service_role_key="sb_secret_dummy_500_key_xyz",
                bucket="billcraft-documents",
                client=err500_client,
            )
            with pytest.raises(RuntimeError, match="HTTP 500") as e_exc:
                err500_driver.read_bytes("attachments/test/e.png")
            assert "sb_secret_dummy_500_key_xyz" not in str(e_exc.value)

            # =====================================================================
            # 6. SECURITY VERIFICATION (Path Normalization, Redaction, Frontend Check)
            # =====================================================================
            for bad_path in ("", "../escape.pdf", f"attachments/{org_a}/../../{org_b}/a.png", "a\\b.png", "a\x00b"):
                with pytest.raises(ValueError):
                    normalize_storage_key(bad_path)

            redacted_sample = redact_sensitive_text(
                f"apikey={settings.SUPABASE_SERVICE_ROLE_KEY} "
                f"Authorization: Bearer {settings.SUPABASE_SERVICE_ROLE_KEY} "
                f"db={settings.DATABASE_URL}"
            )
            assert settings.SUPABASE_SERVICE_ROLE_KEY not in redacted_sample

            src_dir = Path(__file__).resolve().parents[3] / "src"
            for js_file in src_dir.rglob("*"):
                if js_file.is_file():
                    content = js_file.read_text(encoding="utf-8", errors="ignore")
                    assert "SUPABASE_SERVICE_ROLE_KEY" not in content
                    assert settings.SUPABASE_SERVICE_ROLE_KEY not in content

            # =====================================================================
            # 4. DELETE TESTING (Only Temporary Test Files Created Above)
            # =====================================================================
            for key in list(created_storage_keys):
                deleted = storage.delete_bytes(key)
                assert deleted is True, f"Failed deleting temporary test key: {key}"
                assert storage.exists(key) is False, f"Key still exists after delete: {key}"
                assert storage.read_bytes(key) is None, f"Key still readable after delete: {key}"
                # Idempotent repeat delete returns False
                assert storage.delete_bytes(key) is False
                created_storage_keys.remove(key)

    finally:
        # Clean up any remaining temporary storage objects if an assertion failed mid-test
        for leftover_key in created_storage_keys:
            try:
                storage.delete_bytes(leftover_key)
            except Exception:
                pass
        # Clean up ONLY temporary test organizations and users created in this run
        _cleanup_temporary_orgs_and_users(created_org_ids, created_user_ids)
