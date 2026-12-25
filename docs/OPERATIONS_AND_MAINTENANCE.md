# BillCraft — Operations, Monitoring & Maintenance Guide

## 1. Health & Readiness Monitoring Endpoints

| Endpoint | Purpose | Expected `200` Response | Failure Code |
| :--- | :--- | :--- | :---: |
| `GET /api/v1/health` | Liveness probe (process alive) | `{"status":"ok","service":"billcraft-fastapi",...}` | — |
| `GET /api/v1/health/db` | Supabase Cloud PostgreSQL connectivity (`SELECT 1`) | `{"status":"ok","dialect":"postgresql","detail":"ok"}` | `503` |
| `GET /api/v1/health/storage` | Storage probe (`supabase` private-bucket check or `local` write test) | `{"status":"ok","driver":"supabase\|local","detail":"ok"}` | `503` |
| `GET /api/v1/health/ready` | Combined load-balancer readiness probe (DB + Storage) | `{"status":"ready","checks":{...}}` | `503` |

Configure reverse-proxy/container orchestrator readiness checks against `/api/v1/health/ready` every 15–30 seconds and alert immediately on non-200 responses.

---

## 2. Structured Application Logging & Secret Redaction
- Set `LOG_FORMAT=json` and `LOG_LEVEL=INFO` in production (`backend/app/core/logging_config.py`).
- Every HTTP request gets a correlation `X-Request-Id` header and structured JSON log entry (`timestamp`, `level`, `logger`, `requestId`, `message`).
- Authorization `Bearer` tokens, PostgreSQL connection passwords, Supabase `apikey` / `sb_secret_` / `sbp_` secrets, and raw JWTs are automatically redacted (`[REDACTED]` / `[REDACTED_JWT]`) before log emission.
- Unhandled server exceptions are logged internally with full stack trace + `requestId`, while clients receive a sanitized `500` payload (`{"detail":"Internal server error","requestId":"..."}`).

---

## 3. Key Operational Troubleshooting

### A. Supabase Cloud PostgreSQL Connectivity (`/api/v1/health/db` returning `503`)
1. Confirm `DATABASE_URL` uses `postgresql+psycopg://` and valid Supabase credentials with TLS (`sslmode=require`).
2. If connecting via **Supavisor Transaction Pooler (`:6543`)**, confirm `DB_USE_POOLER=auto` (or `true`) so `prepare_threshold=None` and `NullPool` are active and startup `options` are omitted.
3. For Alembic migrations failing on `:6543`, set `DIRECT_DATABASE_URL` to Supabase's **Direct or Session Pooler (`:5432`)** URI.
4. Check Supabase Network Restrictions and active connection quotas in the Supabase Dashboard.

### B. Supabase Storage Failures (`/api/v1/health/storage` returning `503`)
- **Supabase (`STORAGE_DRIVER=supabase`):**
  1. Verify `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_STORAGE_BUCKET` exist in the container environment.
  2. Confirm the bucket exists in Supabase Storage and has **Public bucket = OFF (`public: false`)** — BillCraft intentionally fails `/health/storage` if the bucket is misconfigured as public.
- **Local Dev (`STORAGE_DRIVER=local`):** Verify `LOCAL_STORAGE_DIR` permissions and disk space (`df -h`).

### C. PDF Generation Failures (`502` / `504`)
1. Inspect backend logs filtering by `requestId` or `Playwright PDF rendering`.
2. Verify Chromium binary and OS shared libraries (`libnss3`, `libgbm1`, `fonts-noto-core`) are installed.
3. Ensure at least 1–2 GB RAM per backend container (`MAX_CONCURRENT_RENDERS=4`).

### D. Rate Limiting (`429 Too Many Requests`)
- Auth routes (`/auth/login`, `/auth/register`, `/auth/refresh`) default to `15/minute` per client IP (`X-Forwarded-For` leftmost hop). Ensure your reverse proxy sets `X-Forwarded-For` accurately.

---

## 4. Zero-Downtime Update & Rollback Procedure
1. **Pre-Upgrade Backup:** Confirm Supabase daily backup/PITR is healthy and take an optional logical snapshot using `scripts/backup_postgres.sh` against `DIRECT_DATABASE_URL`.
2. **Test Migration First:** Verify `alembic upgrade head` on your separate Supabase staging/test project.
3. **Deploy & Migrate:** Deploy the new container image; `alembic upgrade head` executes using `DIRECT_DATABASE_URL` prior to starting Gunicorn workers.
4. **Verify:** Poll `/api/v1/health/ready` until `200 OK`, then verify login, file upload, and PDF download smoke tests.
5. **Rollback:** Re-deploy the previous tagged container image; only run `alembic downgrade` or restore from Supabase PITR / pre-upgrade backup if a schema change is incompatible with the previous release.
