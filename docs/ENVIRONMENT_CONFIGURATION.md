# BillCraft — Environment Configuration Reference

## 1. Backend Environment Variables (`backend/.env` or Container Env)

| Variable | Required in Prod | Default | Description |
| :--- | :---: | :--- | :--- |
| `ENVIRONMENT` | Yes | `development` | `development`, `test`, `staging`, or `production`. Enables strict startup validation in `staging`/`production`. |
| `DATABASE_URL` | Yes | `postgresql+psycopg://...` | Production Supabase Cloud PostgreSQL URI (Supavisor transaction pooler `:6543` or session/direct `:5432`). Local dev uses local PostgreSQL. |
| `DIRECT_DATABASE_URL` | Recommended (when using `:6543` pooler) | — | Direct or Session Pooler (`:5432`) Supabase PostgreSQL URI used automatically by Alembic migrations (`migrations/env.py`). Falls back to `DATABASE_URL` if unset. |
| `DB_SSL_MODE` | No | `auto` | TLS mode (`auto`, `require`, `verify-ca`, `verify-full`). `auto` enforces `sslmode=require` on all remote/Supabase hosts; insecure modes are rejected for Supabase/remote deployed envs. |
| `DB_USE_POOLER` | No | `auto` | Supavisor transaction pooling mode (`auto`, `true`, `false`). `auto` detects port `6543` / `pgbouncer=true` and automatically sets `prepare_threshold=None`, `NullPool`, and omits startup `options`. |
| `DB_POOL_SIZE` | No | `10` | SQLAlchemy pool size per worker (used for direct/session connections; bypassed under `NullPool` when transaction pooler is active). |
| `DB_MAX_OVERFLOW` | No | `20` | Burst connections above `DB_POOL_SIZE` (direct/session mode). |
| `DB_POOL_TIMEOUT` | No | `30` | Seconds to wait for a pool connection (direct/session mode). |
| `DB_POOL_RECYCLE` | No | `1800` | Seconds before recycling idle connections (direct/session mode). |
| `DB_STATEMENT_TIMEOUT_MS` | No | `30000` | PostgreSQL per-statement timeout in ms (applied on direct/session connections; skipped on transaction pooler startup options). |
| `JWT_SECRET` | Yes | *(dev default)* | Existing FastAPI access JWT secret. **Must be ≥32 random chars** in `staging`/`production`. |
| `JWT_REFRESH_SECRET` | Yes | *(dev default)* | Existing FastAPI refresh JWT secret. **Must be ≥32 random chars** and **distinct** from `JWT_SECRET`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` | Short-lived access JWT TTL. |
| `REFRESH_TOKEN_EXPIRE_DAYS` | No | `14` | Rotating refresh JWT TTL. |
| `STORAGE_DRIVER` | Yes | `local` | `"supabase"` in production; `"local"` for local development. **No S3 credentials are required.** (`"s3"` remains optional/unused.) |
| `LOCAL_STORAGE_DIR` | When `local` | `./storage` | Local development directory for PDFs, logos, signatures, and form uploads. |
| `SUPABASE_URL` | When `supabase` | — | Supabase project HTTPS URL (`https://<project-ref>.supabase.co`). Must use `https://` in staging/production. |
| `SUPABASE_SERVICE_ROLE_KEY` | When `supabase` | — | Server-side Supabase service role key (secret). **Never expose to browser or `VITE_*` variables.** |
| `SUPABASE_STORAGE_BUCKET` | When `supabase` | `billcraft-documents` | Name of the **private** Supabase Storage bucket (`public=false`). Health check fails if bucket is public. |
| `SUPABASE_STORAGE_TIMEOUT_SECONDS` | No | `30` | HTTP timeout for Supabase Storage REST requests. |
| `CORS_ORIGINS` | Yes | `http://localhost:3000,...` | Comma-separated allowed browser SaaS origins. **Wildcard `*` is rejected in `production`.** |
| `TRUSTED_HOSTS` | Recommended | `*` | Comma-separated allowed HTTP `Host` headers (e.g. `api.yourdomain.com,127.0.0.1`). |
| `APP_URL` | Optional | — | Primary web origin automatically appended to `CORS_ORIGINS`. |
| `LOG_LEVEL` | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_FORMAT` | No | `text` | Set `json` in production. Bearer tokens, DB passwords, Supabase `apikey` values, and JWTs are redacted automatically. |
| `ENABLE_API_DOCS` | No | `false` in prod | Controls `/api/v1/docs`, `/api/v1/redoc`, and `/api/v1/openapi.json`. |
| `EXPOSE_ERROR_DETAILS` | No | `false` in prod | Controls whether `/health/db` and `/health/storage` return raw error text. |
| `FORCE_HTTPS_HEADERS` | Recommended | `false` | Set `true` behind HTTPS termination to emit `Strict-Transport-Security`. |
| `REQUEST_TIMEOUT_SECONDS` | No | `45` | HTTP middleware request timeout (`504` on expiry). |
| `RATE_LIMIT_ENABLED` | No | `true` | Enables SlowAPI IP rate limiting. |
| `RATE_LIMIT_DEFAULT` | No | `120/minute` | Global per-IP default limit. |
| `RATE_LIMIT_AUTH` | No | `15/minute` | Strict limit for `/auth/login`, `/auth/register`, `/auth/refresh`. |
| `RATE_LIMIT_PUBLIC` | No | `30/minute` | Strict limit for `/public/quotations/*` endpoints. |

---

## 2. Frontend Build Variables (Browser SaaS — Vite `import.meta.env.*`)

| Variable | Production Browser SaaS | Local Dev | Notes |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `/api/v1` (or `https://api.yourdomain.com/api/v1`) | `/api/v1` | **Never hardcode `http://localhost` in production builds.** |
| `VITE_SHOW_DEMO_CREDENTIALS` | Unset / `false` | Optional `true` | `AuthPage.jsx` suppresses demo credentials unless `import.meta.env.DEV` AND `true`. |

> **Security Rule:** Never put `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `DIRECT_DATABASE_URL`, `JWT_SECRET`, or `JWT_REFRESH_SECRET` into any `VITE_*` variable. All database and storage access flows strictly through the FastAPI backend.

---

## 3. Environment Profiles

- **Local Development:** `ENVIRONMENT=development`, local `DATABASE_URL`, `STORAGE_DRIVER=local`, `LOCAL_STORAGE_DIR=./storage` (zero Supabase or S3 credentials required).
- **Production SaaS:** `ENVIRONMENT=production`, Supabase Cloud `DATABASE_URL` + `DIRECT_DATABASE_URL`, `DB_SSL_MODE=require`, `STORAGE_DRIVER=supabase` with private `SUPABASE_STORAGE_BUCKET`, `LOG_FORMAT=json`, explicit `CORS_ORIGINS`.
