# BillCraft — Phase 10 Production Readiness & Security Audit

**Audit Date:** 2026-11-14  
**Scope:** Full-stack inspection of FastAPI backend (`backend/`), PostgreSQL migrations (`backend/migrations/`), Playwright PDF & Storage subsystems, React + Vite frontend (`src/`), Deployment configs (`deployment/`), and Desktop packaging readiness (Tauri 2).  
**Authoritative Production Architecture:** React + Vite SPA / Tauri 2 Windows Desktop → HTTPS Reverse Proxy → FastAPI (`uvicorn`/`gunicorn`) → PostgreSQL 15+ & Local/S3 Storage + Playwright Chromium.  
*(The Node.js `server/` preview runtime is excluded from production billing and must not be deployed as the production API.)*

---

## 1. Executive Risk Summary

| Severity | Count | Key Findings |
| :--- | :---: | :--- |
| **CRITICAL** | 3 | Dev JWT secrets fallback in `config.py`; hardcoded demo credentials in `AuthPage.jsx`; `slowapi` rate limiting missing middleware/auth limits |
| **HIGH** | 5 | OpenAPI/Swagger & raw DB errors exposed in prod; permissive CORS (`*`) & missing security headers; un-tuned DB pool & missing timeouts/lifespan shutdown; missing `/health/storage` & upload pre-read size cap; Tauri 2 desktop client missing & Windows toolchain unavailable in Linux container |
| **MEDIUM** | 4 | Password bounds & refresh token replay hardening; desktop/web storage & API base URL HTTPS enforcement; `docker-compose.yml` dev defaults & single-worker `uvicorn`; missing backup/restore verification & runbooks |
| **LOW** | 2 | `npm audit` lockfile mismatch (`bun.lock` vs `package-lock.json`); SPA deep-link rewrite docs needed for Nginx/Caddy |

**Gate Decision:** Do not package or tag a production release until all **Critical** and **High** runtime/security findings are resolved and verified.

---

## 2. Detailed Audit by Domain

### A. Authentication, JWT, Refresh Tokens & Passwords
- **Strengths:**
  - Passwords hashed with **Argon2id** (`argon2-cffi==23.1.0`) in `backend/app/core/security.py`.
  - Access tokens (30 min default) and refresh tokens (14 days default) use **separate secrets** (`JWT_SECRET`, `JWT_REFRESH_SECRET`) and explicit `type` claims (`"access"` vs `"refresh"`).
  - Refresh tokens are SHA-256 hashed before persistence in `refresh_tokens`, rotated on `/api/v1/auth/refresh`, and revoked on `/api/v1/auth/logout`.
  - Bearer token authentication (`Authorization: Bearer ...`) eliminates ambient cookie **CSRF** risk completely.
- **Risks Identified:**
  - **[CRITICAL]** `backend/app/core/config.py` ships default dev strings (`billcraft-dev-jwt-secret-change-in-production`) with no `ENVIRONMENT` guard preventing startup in production with weak, default, or identical JWT secrets.
  - **[CRITICAL]** `src/pages/AuthPage.jsx` pre-populates `rajesh@shreeenterprises.in` / `BillCraft@2026` and displays a "Demo Workspace Credentials" card in production builds.
  - **[MEDIUM]** `RegisterRequest.password` (`dto.py`) enforces `min_length=6` with no `max_length` (Argon2 CPU/memory exhaustion risk on massive payloads) and `refresh_tokens()` rejects reused revoked tokens with `401` without revoking sibling tokens for replay containment.

### B. Authorization, Organization Isolation & RBAC
- **Strengths:**
  - Every tenant-scoped endpoint resolves `OrgContext` via `require_org_role()` verifying active membership in `organization_users` for `X-Organization-Id`.
  - Strict role gates enforced on destructive/sensitive operations (`Owner`/`Admin` required for payment reversal, quotation cancellation, share-link revocation, user/role management, org settings, business profile updates, template deletion).
  - Cross-organization isolation verified across Phases 2–9 integration tests (`403` on non-member org headers, `404` on cross-org resource IDs).
- **Risks Identified:** None structural; maintain regression checks on every protected route.

### C. API Rate Limiting, CORS & Security Headers
- **Strengths:** `slowapi==0.1.9` installed and configured with `app.state.limiter`.
- **Risks Identified:**
  - **[CRITICAL]** `SlowAPIMiddleware` is NOT attached in `backend/app/main.py`, and `/api/v1/auth/login`, `/api/v1/auth/register`, `/api/v1/auth/refresh`, and `/api/v1/public/quotations/*` have no per-endpoint rate limits — brute-force and enumeration protection is currently inactive.
  - **[HIGH]** `main.py` enables `/api/v1/docs` and `/api/v1/openapi.json` unconditionally, configures `allow_methods=["*"]` and `allow_headers=["*"]`, and lacks response security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, conditional `Strict-Transport-Security`) and request timeout handling.

### D. File Upload, Download & Public Quotation Share Links
- **Strengths:**
  - `files.py` validates file extensions, MIME types, magic bytes (`PNG`, `JPEG`, `WEBP`, `PDF`, `CSV`, `TXT`), rejects `<script`/`<html` in text uploads, strips path segments (`_sanitize_filename`), and isolates storage keys by `organization_id`.
  - Public quotation share tokens use `secrets.token_urlsafe(32)`, are SHA-256 hashed before DB storage, never logged or returned after creation, support expiry and revocation, and expose only sanitized snapshots.
- **Risks Identified:**
  - **[HIGH]** `files.py` calls `await file.read()` before verifying size (`5 MB` / `2 MB`), allowing unbounded memory buffering on huge uploads unless guarded via chunked/content-length checks.
  - **[HIGH]** `documents.py` (`GET /documents/{id}/download`) and `public_quotations.py` (`GET /public/quotations/{token}/pdf`) omit `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.

### E. Payment Integrity & Audit Logging
- **Strengths:**
  - `invoice_payments` (migration `0005`) tracks every payment (`Posted`/`Reversed`), uses `SELECT ... FOR UPDATE`, blocks overpayments and Draft/Cancelled payments, restricts reversals to `Owner`/`Admin`, preserves immutable `snapshot_json`, and writes `audit_logs` across all mutations.
- **Risks Identified:** Low/None structural; covered in E2E acceptance test.

### F. PostgreSQL, Migrations & Backup/Restore
- **Strengths:**
  - Running **PostgreSQL 15.20**; migrations `0001` through `0005` cleanly track all 25 ORM tables.
  - Explicit transactions and row-level locking on numbering sequences, quotation conversion, and payments.
- **Risks Identified:**
  - **[HIGH]** `database.py` lacks configurable `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, PostgreSQL `statement_timeout`, and `engine.dispose()` on shutdown.
  - **[MEDIUM]** No documented or verified `pg_dump` / `pg_restore` backup & restore procedure or rollback runbook exists yet.

### G. Storage & Playwright PDF Rendering
- **Strengths:**
  - Clean `StorageDriver` abstraction (`LocalStorageDriver` prevents directory traversal; `S3StorageDriver` lazily loads `boto3` only when `STORAGE_DRIVER=s3`). Local dev does not require S3 credentials.
  - `playwright_renderer.py` runs headless Chromium with `java_script_enabled=False`, external network request interception (`_abort_external_requests` blocks outbound SSRF), per-loop concurrency semaphore (`MAX_CONCURRENT_RENDERS=4`), HTML byte limits (`15 MB`), and asyncio timeouts (`35s`).
- **Risks Identified:**
  - **[HIGH]** No `/api/v1/health/storage` or `/api/v1/health/ready` probe exists to surface storage permission/S3 connectivity issues or PDF Chromium availability.

### H. Frontend & Windows Desktop (Tauri 2)
- **Strengths:**
  - `src/services/api.js` reads `import.meta.env.VITE_API_BASE_URL` (default `/api/v1`) and uses Blob downloads with `Authorization` headers (no unauthenticated download URLs).
  - Plain JavaScript (`.js`/`.jsx`) codebase compiles cleanly with Vite.
- **Risks Identified:**
  - **[CRITICAL]** Hardcoded demo credentials in `src/pages/AuthPage.jsx` (see Section A).
  - **[HIGH]** No `desktop/` Tauri 2 wrapper exists yet (application metadata, Windows installer config, icon, HTTPS API config, Blob/save-dialog desktop file downloads, no embedded DB). Note: Rust/Cargo/WiX/NSIS toolchains are not present in the current Linux container; cross-building a signed `.exe`/`.msi` requires a Windows host or GitHub Actions Windows runner.

### I. Logging, Secrets, Deployment & Dependencies
- **Risks Identified:**
  - **[HIGH]** `/api/v1/health/db` exposes raw database exception messages (`detail: str(exc)`). No structured JSON logging, request-ID middleware, or masked secret logging policy exists.
  - **[MEDIUM]** `deployment/Dockerfile.backend` runs root user with single-worker `uvicorn`; `deployment/docker-compose.yml` contains hardcoded default passwords/secrets and lacks backend healthcheck.
  - **[LOW]** Python packages are pinned cleanly in `backend/requirements.txt`; `npm audit` cannot run directly because `bun.lock` is used instead of `package-lock.json`.

---

## 3. Remediation Plan (Phase 10 Implementation Sequence)
1. **Backend Hardening (`backend/`)**:
   - Add `ENVIRONMENT` (`development` | `staging` | `production`), `LOG_LEVEL`, `TRUSTED_HOSTS`, `REQUEST_TIMEOUT_SECONDS`, DB pool tuning (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`, `DB_STATEMENT_TIMEOUT_MS`), and `RATE_LIMIT_DEFAULT` / auth rate limits to `config.py` — fail fast in `production`/`staging` if dev JWT secrets, short secrets, or wildcard CORS are used.
   - Add `lifespan` (`engine.dispose()`), `SlowAPIMiddleware` + strict per-route limits on `/auth/*` and `/public/quotations/*`, structured JSON logging with Request IDs and redacted secrets, global exception handler, request timeout middleware, tightened CORS, security headers middleware, and disabled Swagger docs in production.
   - Sanitize `/health/db`, add `/health/storage` and `/health/ready`, stream-check upload byte limits in `files.py`, add `nosniff` + `no-store` headers on PDF downloads, and enforce password max length (`128`) + replay revocation in `auth_service.py`.
2. **Production Deployment & PostgreSQL Readiness**:
   - Harden `deployment/Dockerfile.backend` (non-root user, Gunicorn + Uvicorn workers, `HEALTHCHECK`), add `deployment/gunicorn.conf.py`, `deployment/nginx.conf.example`, hardened `deployment/docker-compose.yml`, and executable `scripts/backup_postgres.sh` / `scripts/restore_postgres.sh`.
   - Test `pg_dump` + `pg_restore` against a separate test database (`billcraft_restore_test`).
3. **Frontend Hardening (`src/`)**:
   - Gate demo credentials behind explicit dev-only flag (`import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEMO_CREDENTIALS === 'true'`).
   - Add production API URL / HTTPS validation helper (`src/config/runtime.js`), desktop-aware file download handler (Tauri `save` / browser fallback), and clean error boundary (`ErrorBoundary.jsx`).
4. **Windows Desktop Wrapper (`desktop/`, Tauri 2)**:
   - Create complete Tauri 2 project (`desktop/package.json`, `desktop/src-tauri/Cargo.toml`, `desktop/src-tauri/tauri.conf.json`, `desktop/src-tauri/src/main.rs`, `desktop/src-tauri/src/lib.rs`, `desktop/src-tauri/capabilities/default.json`, Windows `.ico`/`.png` icons, `.env.desktop.example`).
   - Connect exclusively to centralized HTTPS `VITE_API_BASE_URL` with zero embedded PostgreSQL/FastAPI.
5. **Documentation & End-to-End Acceptance Testing**:
   - Create `PRODUCTION_DEPLOYMENT.md`, `ENVIRONMENT_CONFIGURATION.md`, `DATABASE_BACKUP_RESTORE.md`, `WINDOWS_DESKTOP_RELEASE.md`, `OPERATIONS_AND_MAINTENANCE.md`.
   - Write & execute `backend/app/tests/test_phase10_production_and_e2e.py` covering all 21 acceptance steps + security/rate-limit/health/storage checks, plus full Phase 1–10 `pytest`, `npm run test:api`, `vite build`, and `tsc --noEmit`.

---

## 4. Phase 10 Step 2 — Supabase Cloud Architecture Alignment Addendum (2026-11-25)

The production architecture was formally aligned to a **browser-based multi-tenant SaaS** backed by **Supabase Cloud**:

- **Production Database:** **Supabase Cloud PostgreSQL** (replacing any self-hosted production PostgreSQL container).
  - Enforces TLS (`sslmode=require`) automatically on all remote/Supabase URLs (`backend/app/core/config.py`, `backend/app/core/database.py`).
  - Supports **Supavisor Transaction Pooler (`:6543`)** cleanly (`prepare_threshold=None`, `NullPool`, no incompatible startup `options`) and **Direct/Session Pooler (`:5432`)** via `DIRECT_DATABASE_URL` for Alembic migrations (`backend/migrations/env.py`).
  - Existing FastAPI JWT authentication, SQLAlchemy 2 models, and Alembic revisions `0001`–`0005` are preserved without destructive changes.
- **Production Storage:** **Supabase Storage** (`STORAGE_DRIVER=supabase`, `SupabaseStorageDriver` in `backend/app/storage/driver.py`) using `httpx`, server-side `SUPABASE_SERVICE_ROLE_KEY`, and a **private** bucket (`public=false`).
  - Organization-scoped paths (`attachments/{organization_id}/...`, `documents/{organization_id}/...`) and `DocumentFileRepository` tenant checks remain enforced exclusively by FastAPI.
  - No S3 credentials are required; `STORAGE_DRIVER=local` remains default for local development.
- **Supabase Security Requirements Documented:** Disabling Supabase Data API (PostgREST) on `public`, enabling deny-by-default RLS / revoking `anon` & `authenticated` privileges on `public` tables, keeping Storage buckets strictly private, and redacting Supabase keys/JWTs in `logging_config.py`.
- **Windows Desktop Packaging (Tauri 2):** **Postponed.** `desktop/` is preserved without deletion, marked postponed, and decoupled from the normal browser production bundle (`src/config/runtime.js`, `src/services/api.js`, `src/pages/AuthPage.jsx`).

