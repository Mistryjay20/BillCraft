# BillCraft Setup & Local Development Guide

## Runtime Architecture Overview

BillCraft is structured as a modular monolith with separate frontend, backend, and relational database layers:

1. **Frontend (`/src`, `/shared`)**: React 19 (JavaScript `.jsx`/`.js`), Vite, Tailwind CSS v4, Zustand, TanStack Query, TanStack Table, React Hook Form + Zod, React Konva / Konva.js, dnd-kit, Recharts.
2. **Production Python Backend (`/backend`)**: FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic migrations, PostgreSQL 16 (`psycopg`), Argon2id password hashing, JWT authentication, and async Playwright Chromium PDF rendering.
3. **Node.js Runtime Mirror (`/server.ts`, `/server/*`)**: Express + `node:sqlite` + `jsPDF` executing the exact `/api/v1/` contract on port `3000` when Python/PostgreSQL/Chromium system packages are unavailable in sandboxed preview environments.

---

## Option A: Running in the Sandbox / Node.js Environment (Port 3000)

```bash
# 1. Install Node dependencies
npm install

# 2. Start full-stack dev server (Express API + Vite SPA on port 3000)
npm run dev

# 3. Verify API & PDF generation integration suite
npm run test:api
```

Default seeded demo workspace:
- **Email**: `rajesh@shreeenterprises.in`
- **Password**: `BillCraft@2026`
- **Primary Organization**: `Shree Enterprises` (Surat, Gujarat, INR, GSTIN `24AABCS1429B1Z5`)
- **Secondary Organization**: `Apex Retail Surat` (available in top-bar organization switcher to verify tenant isolation)

---

## Option B: Running the Production Python + PostgreSQL + Playwright Backend

### Prerequisites
- Python 3.10+
- PostgreSQL 15+
- Chromium / Playwright browser binaries

### Installation & Database Migration

```bash
cd backend
cp .env.example .env

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Install headless Chromium for HTML/CSS -> PDF rendering
playwright install chromium

# Apply Alembic PostgreSQL migrations (creates all 21 relational tables)
alembic upgrade head

# Run backend unit tests
pytest

# Start FastAPI server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Health Checks & Connecting the Frontend to FastAPI
- Verify service health via `GET /api/v1/health` and live database connectivity via `GET /api/v1/health/db`.
- Set `VITE_API_BASE_URL=http://localhost:8000/api/v1` or `VITE_API_PROXY_TARGET=http://localhost:8000` (proxies `/api` in Vite dev server) when running against the Python service directly.

---

## Storage Abstraction (`local` vs `s3` / Cloudflare R2)

- **Development (`STORAGE_DRIVER=local`)**: Uses `LOCAL_STORAGE_DIR` (default `./storage`) exclusively for storing generated PDFs under `documents/<org_id>/<kind>/<file>.pdf`. All `S3_*` settings (`S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`) are optional, commented out in `.env.example` and `backend/.env.example`, never accessed, and never validated in local mode. No S3 client is initialized.
- **Production (`STORAGE_DRIVER=s3`)**: Uncomment and configure `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, and optional `S3_REGION` / `S3_ENDPOINT_URL` (e.g., `https://<account_id>.r2.cloudflarestorage.com` for Cloudflare R2). S3 credentials are validated and the S3 client is initialized only when `STORAGE_DRIVER=s3`, without changing invoice or PDF generation logic.

---

## Sandbox Note
In environments lacking `pip`, PostgreSQL, or Chromium binaries, `server.ts` + `/server/*` serves the `/api/v1/` REST contract backed by SQLite (`./data/billcraft.db` via `SQLITE_DB_PATH`) and `jsPDF` binary PDF rendering while `/backend/` provides the PostgreSQL + FastAPI + Playwright codebase.
