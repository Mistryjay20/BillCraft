# BillCraft — Production Deployment Guide (Supabase Cloud SaaS)

## 1. Authoritative Production Architecture

```text
  [ Web Browser (React + Vite SPA) ]
               │
               ▼
  HTTPS (TLS 1.2/1.3) Reverse Proxy (Nginx / Caddy / Cloud Load Balancer)
        ├──▶ Static SPA Bundle (`dist/`)
        └──▶ `/api/v1/*` → Gunicorn + UvicornWorker (FastAPI)
                              ├──▶ Existing FastAPI JWT Auth + RBAC + Org Isolation
                              ├──▶ Supabase Cloud PostgreSQL (TLS `sslmode=require`)
                              │      • App runtime: Supavisor Transaction Pooler (:6543) or Session (:5432)
                              │      • Alembic migrations: `DIRECT_DATABASE_URL` (Direct/Session :5432)
                              ├──▶ Supabase Storage (Private Bucket via Server-Side Service Role Key)
                              └──▶ Headless Playwright Chromium (PDF Engine)
```

- **Browser-Based Multi-Tenant SaaS:** BillCraft deploys as a browser SaaS application. Windows desktop (Tauri 2) packaging is **postponed** and excluded from this release.
- **Single Authoritative Backend:** FastAPI is the sole application backend responsible for authentication (existing FastAPI JWT), business logic, PostgreSQL access, and PDF rendering. **Do not deploy the Node.js `server/` preview runtime to production.**
- **No Separate Self-Hosted PostgreSQL Server or S3 Credentials Required:** Production persistence uses **Supabase Cloud PostgreSQL** and **Supabase Storage**.

---

## 2. Supabase Cloud Security Hardening (Mandatory Before Launch)

Because BillCraft preserves its existing FastAPI JWT authentication and connects to Supabase Cloud PostgreSQL directly from FastAPI, **you must lock down Supabase's public Data API and Storage surfaces** so browsers cannot bypass FastAPI authorization:

### A. Disable Supabase Data API (PostgREST) on `public` Schema
1. In **Supabase Dashboard → Project Settings → Data API (API Settings)**, remove `public` from **Exposed schemas** (or disable the Data API entirely if unused).
2. Never expose `SUPABASE_SERVICE_ROLE_KEY` or `DATABASE_URL` to the browser or any `VITE_*` variable.

### B. Row Level Security (RLS) & Database Role Permissions
1. Even with PostgREST disabled on `public`, enable **Row Level Security (RLS)** on all 25 application tables in `public` with **no policies granted to `anon` or `authenticated`** (deny-by-default for public PostgREST roles).
2. Revoke direct table privileges from `anon` and `authenticated` roles:
   ```sql
   REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
   REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
   ```
3. FastAPI connects exclusively server-side using the privileged Supabase PostgreSQL database role (which bypasses RLS as table owner / `postgres` or dedicated backend role) and enforces multi-tenant isolation (`organization_id`) and RBAC on every route.
4. Restrict direct DB access via **Supabase Network Restrictions** (allow only your FastAPI backend egress IPs and CI migration runner IPs where supported).

### C. Private Supabase Storage Bucket Security
1. Create a **private** bucket (e.g., `billcraft-documents`) in **Supabase Dashboard → Storage → Buckets** with **Public bucket = OFF** (`public = false`).
2. Add **no** public or `anon` Storage RLS policies on `storage.objects` for this bucket.
3. FastAPI accesses the bucket exclusively server-side via `SUPABASE_SERVICE_ROLE_KEY` and enforces `organization_id`-scoped object prefixes (`attachments/{organization_id}/...`, `documents/{organization_id}/...`) and `DocumentFileRepository` ownership checks before streaming bytes.
4. BillCraft's `/api/v1/health/storage` and `/api/v1/health/ready` endpoints actively verify that the configured bucket reports `public: false` and fail readiness (`503`) if a bucket is accidentally made public.

---

## 3. Containerized Production Deployment (Docker Compose + Supabase Cloud)

1. Generate strong distinct JWT secrets:
   ```bash
   openssl rand -hex 32   # JWT_SECRET
   openssl rand -hex 32   # JWT_REFRESH_SECRET (must be distinct)
   ```
2. Create `deployment/.env` (never commit secrets):
   ```env
   ENVIRONMENT=production
   LOG_FORMAT=json

   # Supabase Cloud PostgreSQL (TLS enforced automatically)
   DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   DIRECT_DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
   DB_SSL_MODE=require
   DB_USE_POOLER=auto

   # Existing FastAPI JWT Secrets
   JWT_SECRET=<64-char-hex-secret>
   JWT_REFRESH_SECRET=<distinct-64-char-hex-secret>

   # Supabase Storage (Private Bucket)
   STORAGE_DRIVER=supabase
   SUPABASE_URL=https://<project-ref>.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=<supabase-service-role-key>
   SUPABASE_STORAGE_BUCKET=billcraft-documents

   # Browser SaaS Security & CORS
   CORS_ORIGINS=https://billcraft.yourdomain.com
   APP_URL=https://billcraft.yourdomain.com
   FORCE_HTTPS_HEADERS=true
   ```
3. Build and start the FastAPI backend (no local Postgres container is started):
   ```bash
   docker compose --env-file deployment/.env -f deployment/docker-compose.yml up -d --build
   ```
   `Dockerfile.backend` runs `alembic upgrade head` (using `DIRECT_DATABASE_URL` when set) and starts `gunicorn -c /app/deployment/gunicorn.conf.py app.main:app` as non-root user `billcraft` with a built-in `/api/v1/health/ready` healthcheck.

---

## 4. Direct VM / PaaS Deployment & Frontend Build

### A. Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --no-cache-dir -r requirements.txt
playwright install chromium

# Run migrations against Supabase Direct/Session URL (DIRECT_DATABASE_URL)
alembic upgrade head

# Start production ASGI server
exec gunicorn -c ../deployment/gunicorn.conf.py app.main:app
```

### B. Frontend Build & Reverse Proxy
```bash
npm ci --ignore-scripts
VITE_API_BASE_URL=/api/v1 npm run build
```
Serve `dist/` via Nginx (`deployment/nginx.conf.example`) or CDN/static host with SPA fallback (`try_files $uri $uri/ /index.html`) and `/api/v1/` proxied to FastAPI (`127.0.0.1:8000`).

---

## 5. Post-Deploy Verification
```bash
curl -fsS https://billcraft.yourdomain.com/api/v1/health
curl -fsS https://billcraft.yourdomain.com/api/v1/health/db
curl -fsS https://billcraft.yourdomain.com/api/v1/health/storage
curl -fsS https://billcraft.yourdomain.com/api/v1/health/ready
```
Confirm:
- `/api/v1/health/storage` returns `{"status":"ok","driver":"supabase","detail":"ok"}`.
- `/api/v1/docs` and `/api/v1/openapi.json` return `404` when `ENVIRONMENT=production`.
