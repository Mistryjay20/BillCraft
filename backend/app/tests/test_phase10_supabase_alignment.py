"""Phase 10 Step 2 — Supabase Cloud PostgreSQL & Supabase Storage Alignment Tests.

Uses mocked HTTP transports and mocked DB/repository boundaries — never connects to
or mutates any live or production Supabase project.
"""

from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.pool import NullPool

from app.api.v1 import files as files_api
from app.core.config import Settings
from app.core.database import build_engine_kwargs, get_db
from app.core.deps import OrgContext
from app.core.logging_config import redact_sensitive_text
from app.main import app
from app.services import document_service
from app.storage.driver import (
    LocalStorageDriver,
    SupabaseStorageDriver,
    get_storage_driver,
    normalize_storage_key,
)


def _mock_supabase_client(
    *,
    bucket_public: bool = False,
    bucket_status: int = 200,
    store: dict[str, tuple[bytes, str]] | None = None,
    recorded_requests: list[tuple[str, str, dict[str, str]]] | None = None,
) -> httpx.Client:
    """In-memory httpx.MockTransport simulating Supabase Storage REST API."""
    objects = store if store is not None else {}
    reqs = recorded_requests if recorded_requests is not None else []

    def handler(request: httpx.Request) -> httpx.Response:
        reqs.append((request.method, str(request.url), dict(request.headers)))

        # Verify server-side service role auth headers on every request
        auth = request.headers.get("authorization", "")
        apikey = request.headers.get("apikey", "")
        if not auth.startswith("Bearer ") or not apikey:
            return httpx.Response(401, json={"error": "unauthorized"})

        path = request.url.path
        if path.startswith("/storage/v1/bucket/"):
            if bucket_status != 200:
                return httpx.Response(bucket_status, json={"error": "bucket_not_found"})
            bucket_name = path.removeprefix("/storage/v1/bucket/")
            return httpx.Response(
                200,
                json={"id": bucket_name, "name": bucket_name, "public": bucket_public},
            )

        if path.startswith("/storage/v1/object/"):
            rest = path.removeprefix("/storage/v1/object/")
            if request.method == "DELETE" and "/" not in rest:
                body = request.read()
                import json

                payload = json.loads(body.decode("utf-8"))
                prefixes = payload.get("prefixes", [])
                deleted = []
                for key in prefixes:
                    if key in objects:
                        del objects[key]
                        deleted.append({"name": key})
                return httpx.Response(200, json=deleted)

            _, _, key = rest.partition("/")
            if request.method == "POST":
                objects[key] = (request.read(), request.headers.get("content-type", "application/octet-stream"))
                return httpx.Response(200, json={"Key": rest})
            if request.method == "GET":
                if key not in objects:
                    return httpx.Response(400, json={"statusCode": "404", "error": "not_found", "message": "Object not found"})
                data, ctype = objects[key]
                return httpx.Response(200, content=data, headers={"content-type": ctype})
            if request.method == "HEAD":
                if key not in objects:
                    return httpx.Response(404)
                return httpx.Response(200)

        return httpx.Response(404, json={"error": "unknown_route"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_supabase_postgres_tls_pooler_and_migration_configuration():
    # 1. Supabase Transaction Pooler (port 6543): auto-enforces sslmode=require,
    #    disables prepared statements, omits startup options, and uses NullPool.
    tx_url = "postgresql+psycopg://postgres.demo:pass123@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    direct_url = "postgresql+psycopg://postgres.demo:pass123@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL=tx_url,
        DIRECT_DATABASE_URL=direct_url,
        JWT_SECRET="a" * 48,
        JWT_REFRESH_SECRET="b" * 48,
        CORS_ORIGINS="https://app.billcraft.example.com",
        STORAGE_DRIVER="supabase",
        SUPABASE_URL="https://demo.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="sb_secret_mock_service_role_key_123456",
        SUPABASE_STORAGE_BUCKET="billcraft-documents",
    )

    assert cfg.uses_transaction_pooler is True
    assert cfg.effective_migration_database_url == direct_url

    runtime_url, runtime_kwargs = build_engine_kwargs(cfg)
    assert runtime_url == tx_url
    assert runtime_kwargs["poolclass"] is NullPool
    assert runtime_kwargs["connect_args"]["sslmode"] == "require"
    assert runtime_kwargs["connect_args"]["prepare_threshold"] is None
    assert "options" not in runtime_kwargs["connect_args"]

    # Alembic migrations automatically select DIRECT_DATABASE_URL with TLS and NullPool
    mig_url, mig_kwargs = build_engine_kwargs(cfg, for_migrations=True)
    assert mig_url == direct_url
    assert mig_kwargs["poolclass"] is NullPool
    assert mig_kwargs["connect_args"]["sslmode"] == "require"
    assert "prepare_threshold" not in mig_kwargs["connect_args"]
    assert "options" not in mig_kwargs["connect_args"]

    # 2. Direct/Session Supabase connection (port 5432): uses SQLAlchemy pool + statement_timeout + TLS
    session_cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL=direct_url,
        JWT_SECRET="a" * 48,
        JWT_REFRESH_SECRET="b" * 48,
        CORS_ORIGINS="https://app.billcraft.example.com",
        STORAGE_DRIVER="supabase",
        SUPABASE_URL="https://demo.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="sb_secret_mock_service_role_key_123456",
        SUPABASE_STORAGE_BUCKET="billcraft-documents",
    )
    assert session_cfg.uses_transaction_pooler is False
    _, session_kwargs = build_engine_kwargs(session_cfg)
    assert "poolclass" not in session_kwargs
    assert session_kwargs["pool_size"] == 10
    assert session_kwargs["pool_pre_ping"] is True
    assert session_kwargs["connect_args"]["sslmode"] == "require"
    assert session_kwargs["connect_args"]["options"] == "-c statement_timeout=30000"

    # 3. Rejects insecure sslmode=disable on Supabase Cloud PostgreSQL
    with pytest.raises(ValueError, match="requires TLS"):
        Settings(
        _env_file=None,
            ENVIRONMENT="development",
            DATABASE_URL="postgresql+psycopg://postgres.demo:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=disable",
        )

    # 4. Local development PostgreSQL + local storage requires zero Supabase or S3 credentials
    local_cfg = Settings(
        _env_file=None,
        ENVIRONMENT="development",
        DATABASE_URL="postgresql+psycopg://billcraft:billcraft@localhost:5432/billcraft",
        STORAGE_DRIVER="local",
        LOCAL_STORAGE_DIR="./storage",
        SUPABASE_URL=None,
        SUPABASE_SERVICE_ROLE_KEY=None,
        S3_BUCKET=None,
        S3_ACCESS_KEY_ID=None,
        S3_SECRET_ACCESS_KEY=None,
    )
    assert local_cfg.uses_transaction_pooler is False
    _, local_kwargs = build_engine_kwargs(local_cfg)
    assert "sslmode" not in local_kwargs["connect_args"]
    assert local_kwargs["connect_args"]["options"] == "-c statement_timeout=30000"


def test_supabase_storage_config_validation_and_secret_redaction():
    # Missing SUPABASE_SERVICE_ROLE_KEY rejected when STORAGE_DRIVER=supabase
    with pytest.raises(ValueError, match="SUPABASE_SERVICE_ROLE_KEY"):
        Settings(
        _env_file=None,
            ENVIRONMENT="development",
            DATABASE_URL="postgresql+psycopg://billcraft:billcraft@localhost:5432/billcraft",
            STORAGE_DRIVER="supabase",
            SUPABASE_URL="https://demo.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY=None,
        )

    # Non-HTTPS SUPABASE_URL rejected in production
    with pytest.raises(ValueError, match="https://"):
        Settings(
        _env_file=None,
            ENVIRONMENT="production",
            DATABASE_URL="postgresql+psycopg://postgres.demo:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require",
            JWT_SECRET="a" * 48,
            JWT_REFRESH_SECRET="b" * 48,
            CORS_ORIGINS="https://app.billcraft.example.com",
            STORAGE_DRIVER="supabase",
            SUPABASE_URL="http://demo.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="sb_secret_mock_service_role_key_123456",
            SUPABASE_STORAGE_BUCKET="billcraft-documents",
        )

    # Valid Supabase Storage config needs zero S3 credentials
    valid_cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+psycopg://postgres.demo:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require",
        JWT_SECRET="a" * 48,
        JWT_REFRESH_SECRET="b" * 48,
        CORS_ORIGINS="https://app.billcraft.example.com",
        STORAGE_DRIVER="supabase",
        SUPABASE_URL="https://demo.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="sb_secret_mock_service_role_key_123456",
        SUPABASE_STORAGE_BUCKET="billcraft-documents",
        S3_BUCKET=None,
        S3_ACCESS_KEY_ID=None,
        S3_SECRET_ACCESS_KEY=None,
    )
    driver = get_storage_driver(valid_cfg)
    assert isinstance(driver, SupabaseStorageDriver)
    assert driver.driver_name == "supabase"

    # Log secret redaction masks Supabase keys, apikey headers, JWTs, and DB credentials
    leaked = (
        "Supabase error apikey=sb_secret_live_99999 "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.signature12345 "
        "url=postgresql+psycopg://postgres.ref:topsecret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    )
    redacted = redact_sensitive_text(leaked)
    assert "sb_secret_live_99999" not in redacted
    assert "signature12345" not in redacted
    assert "topsecret" not in redacted


def test_supabase_storage_driver_crud_health_and_key_safety(tmp_path):
    store: dict[str, tuple[bytes, str]] = {}
    requests_log: list[tuple[str, str, dict[str, str]]] = []
    mock_client = _mock_supabase_client(bucket_public=False, store=store, recorded_requests=requests_log)

    driver = SupabaseStorageDriver(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_test_key_12345",
        bucket="billcraft-documents",
        client=mock_client,
    )

    # Path traversal and unsafe keys must be rejected before any HTTP call
    for bad_key in ("", "../secret.pdf", "attachments/org-a/../../org-b/inv.pdf", "bad\\key.pdf", "bad\x00key"):
        with pytest.raises(ValueError):
            normalize_storage_key(bad_key)

    org_id = str(uuid.uuid4())
    key = f"documents/{org_id}/invoices/INV-0001.pdf"
    pdf_bytes = b"%PDF-1.4\n%BillCraft mock invoice\n%%EOF"

    assert driver.exists(key) is False
    assert driver.read_bytes(key) is None

    stored_key = driver.save_bytes(key, pdf_bytes, content_type="application/pdf")
    assert stored_key == key
    assert driver.exists(key) is True
    assert driver.read_bytes(key) == pdf_bytes

    # Health check passes for private bucket (public=false)
    ok, detail = driver.check_health()
    assert ok is True
    assert detail == "ok"

    # Delete removes object cleanly
    assert driver.delete_bytes(key) is True
    assert driver.exists(key) is False
    assert driver.delete_bytes(key) is False

    # Health check FAILS if bucket is misconfigured as public=true
    public_driver = SupabaseStorageDriver(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_test_key_12345",
        bucket="billcraft-documents",
        client=_mock_supabase_client(bucket_public=True),
    )
    pub_ok, pub_detail = public_driver.check_health()
    assert pub_ok is False
    assert "private" in pub_detail.lower()

    # Local storage remains completely functional for local development
    local_driver = LocalStorageDriver(str(tmp_path / "local-dev-storage"))
    local_driver.save_bytes(key, pdf_bytes, "application/pdf")
    assert local_driver.read_bytes(key) == pdf_bytes
    assert local_driver.check_health() == (True, "ok")


def test_org_scoped_file_isolation_with_supabase_storage(monkeypatch):
    """Verify FastAPI enforces organization isolation on Supabase Storage uploads and downloads."""
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    user_a = SimpleNamespace(id=uuid.uuid4())
    user_b = SimpleNamespace(id=uuid.uuid4())

    store: dict[str, tuple[bytes, str]] = {}
    requests_log: list[tuple[str, str, dict[str, str]]] = []
    supa_driver = SupabaseStorageDriver(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_test_key_12345",
        bucket="billcraft-documents",
        client=_mock_supabase_client(bucket_public=False, store=store, recorded_requests=requests_log),
    )

    saved_records: dict[uuid.UUID, object] = {}

    class FakeSession:
        def add(self, obj):
            if hasattr(obj, "storage_key") and hasattr(obj, "id"):
                saved_records[obj.id] = obj

        def commit(self):
            return None

    class FakeDocFileRepo:
        def __init__(self, _db, organization_id):
            self.organization_id = organization_id

        def get_file_by_id(self, fid):
            rec = saved_records.get(fid)
            if rec and rec.organization_id == self.organization_id:
                return rec
            return None

    monkeypatch.setattr(document_service, "get_storage", lambda: supa_driver)
    monkeypatch.setattr(files_api, "DocumentFileRepository", FakeDocFileRepo)
    monkeypatch.setattr(files_api, "write_audit_log", lambda *args, **kwargs: None)

    ctx_a = OrgContext(user=user_a, organization_id=org_a, role="Owner")
    ctx_b = OrgContext(user=user_b, organization_id=org_b, role="Owner")

    # 1. Org A uploads a PNG attachment -> stored under attachments/{org_a}/... in Supabase Storage
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    result = files_api._persist_org_file(
        db=FakeSession(),
        ctx=ctx_a,
        data=png_bytes,
        file_name="company-logo.png",
        mime_type="image/png",
        purpose="form_upload",
    )
    file_id = uuid.UUID(result["fileId"])
    rec = saved_records[file_id]
    assert rec.storage_driver == "supabase"
    assert rec.storage_key.startswith(f"attachments/{org_a}/{file_id}/")
    assert rec.storage_key in store

    # 2. Org A retrieves its own file -> 200 with exact bytes & nosniff header
    resp_a = files_api.get_org_file(str(file_id), ctx=ctx_a, db=FakeSession())
    assert resp_a.status_code == 200
    assert resp_a.body == png_bytes
    assert resp_a.headers["x-content-type-options"] == "nosniff"

    # 3. Org B attempts to retrieve Org A's file -> 404 and ZERO GET requests sent to Supabase Storage
    req_count_before = len(requests_log)
    with pytest.raises(files_api.HTTPException) as exc_info:
        files_api.get_org_file(str(file_id), ctx=ctx_b, db=FakeSession())
    assert exc_info.value.status_code == 404
    assert len(requests_log) == req_count_before

    # 4. /api/v1/health/storage reports active driver="supabase" cleanly
    app.dependency_overrides[get_db] = lambda: FakeSession()
    try:
        with TestClient(app) as tc:
            h_res = tc.get("/api/v1/health/storage")
            assert h_res.status_code == 200
            assert h_res.json() == {"status": "ok", "driver": "supabase", "detail": "ok"}
    finally:
        app.dependency_overrides.clear()
