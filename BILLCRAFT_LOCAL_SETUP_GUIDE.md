# BillCraft Local Setup Guide

## Purpose and runtime choice

Use the React/Vite frontend with the FastAPI/PostgreSQL backend for development that should match the authoritative application. The root `npm run dev` and `npm start` commands start the legacy Express/SQLite preview in `server.ts`; they are not production-equivalent and are not used in the instructions below.

Do not start FastAPI until `DATABASE_URL` is verified to point to a local or disposable PostgreSQL database. This checkout has `backend/.env`; a safe, value-free check confirmed its database URLs target Supabase and Supabase Storage configuration is present. No values were printed and no connection was made. Starting FastAPI with that file unmodified may connect to Supabase.

## 1. Required software and versions

- Windows PowerShell commands below assume Windows 10/11.
- Node.js 22 is installed locally (detected version: 22.23.4). The frontend manifest uses React 19 and Vite 8.
- Bun is the frontend package manager indicated by the root `bun.lock` (lockfile version 2). No Bun version is pinned by the project. Bun is not currently installed in this environment. The official Windows installation instructions are at [Bun installation](https://bun.sh/docs/installation).
- Python 3.12 is installed in the backend virtual environment (detected version: 3.12.7). Backend dependencies are pinned in `backend/requirements.txt`.
- PostgreSQL 15 or later, as documented by `docs/SETUP.md`. Use a local/disposable instance with the application schema already prepared and a restricted `billcraft_app` runtime role.
- Playwright Chromium is needed for PDF rendering. The Python Playwright package is installed, but the local Playwright browser cache is absent.

## 2. Dependency installation

### Frontend

Install Bun for the current user, open a new PowerShell terminal, and run from the project root:

```powershell
powershell -c "irm bun.sh/install.ps1|iex"
bun --version
bun install --frozen-lockfile
```

This uses the existing `bun.lock` and should not change the package manifest or lockfile. Do not use `npm run dev` to start the FastAPI-backed frontend.

### Backend

The existing `backend/.venv` already contains every package in `backend/requirements.txt` at its exact declared version. A package-version check found no missing or mismatched requirements. The virtual environment currently has no importable `pip` module. `ensurepip` is available, but its bootstrap attempt failed because Windows denied access to its temporary directory; no backend dependency was installed or upgraded.

For a fresh Python 3.12 environment, the install commands are:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m ensurepip --upgrade
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\playwright.exe install chromium
```

If `ensurepip` encounters the same temporary-directory permission error, correct the workstation's temporary-directory permissions or choose an authorized writable temporary directory before retrying. Do not install dependencies globally. The Chromium installation is needed for PDF rendering; it was not downloaded in this setup task.

## 3. Local configuration and database prerequisites

The FastAPI settings loader reads the root `.env` and `backend/.env`, while process-level environment values take precedence. Keep secrets out of `VITE_*` variables and the frontend. For local development, configure process-level values for a local/disposable PostgreSQL database and local storage instead of copying the existing Supabase settings.

Required or relevant variable **names** (values intentionally omitted):

- FastAPI runtime: `DATABASE_URL`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `CORS_ORIGINS`, `ENVIRONMENT`, `STORAGE_DRIVER`, `LOCAL_STORAGE_DIR`.
- Frontend-to-backend routing: `VITE_API_PROXY_TARGET` or `VITE_API_BASE_URL`.
- Alembic only: `DIRECT_DATABASE_URL`. It is not needed to start FastAPI, and this guide does not run Alembic.
- Supabase Storage only: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`. These are not needed when local storage is selected. Never put a service-role key in frontend configuration.

Before startup, verify out of band that:

1. The runtime `DATABASE_URL` resolves to the intended local/disposable PostgreSQL instance, uses the SQLAlchemy `psycopg` driver, and connects as `billcraft_app`.
2. That database has the schema and protections required by this checkout already applied. Its migration state is not known here; no migrations are run by this guide.
3. The runtime role is restricted. The FastAPI lifespan checks the role at startup and refuses to start for an unexpected role or disallowed privileges.
4. `STORAGE_DRIVER` selects local storage for this local run, unless a separately approved test Storage environment is intentionally being used.

`DATABASE_URL` is used by FastAPI. `DIRECT_DATABASE_URL` is selected for Alembic and may contain a more privileged migration credential. Do not use the migration URL as the runtime URL. No database server or schema was verified during this task.

## 4. Start the FastAPI backend

Open a dedicated PowerShell terminal. First ensure the process environment overrides the existing Supabase-targeted dotenv configuration with the verified local database and local-only settings described above. Do not copy or display values from `.env`.

From the project root:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Backend URLs:

- API base: `http://127.0.0.1:8000/api/v1`
- Health: `http://127.0.0.1:8000/api/v1/health`
- Database health: `http://127.0.0.1:8000/api/v1/health/db` (connects to the configured database)
- API docs in development: `http://127.0.0.1:8000/api/v1/docs`

The health route checks the HTTP service. The database health route is only for use after confirming the configured target is the intended local/disposable database.

## 5. Start the React/Vite frontend

After frontend dependencies are installed, open a second PowerShell terminal at the project root. Point the Vite proxy at the local FastAPI origin for that terminal session, then start Vite:

```powershell
$env:VITE_API_PROXY_TARGET = 'http://127.0.0.1:8000'
bun run vite --host 127.0.0.1 --port 5173
```

Vite serves the frontend at `http://127.0.0.1:5173`. The frontend defaults to `/api/v1`; `vite.config.ts` proxies `/api` when `VITE_API_PROXY_TARGET` is set. The variable assignment above is process-local and does not edit a project environment file.

## 6. Verify both services

1. Confirm the Vite terminal reports its local URL, then open `http://127.0.0.1:5173`.
2. Request `http://127.0.0.1:8000/api/v1/health` and confirm a successful health response.
3. Only after the database target is verified, request `/api/v1/health/db` and confirm database readiness.
4. If the browser reports API errors, confirm the FastAPI process is running and Vite's proxy target is the local backend origin.

These are startup checks, not evidence that the application was started or connected during this task.

## 7. Common startup errors

- **`bun` is not recognized:** Bun is not installed or not on `PATH`. Install it for the current user, open a new terminal, and confirm `bun --version` before dependency installation.
- **Frozen lockfile or package resolution error:** Keep `package.json` and `bun.lock` together and run `bun install --frozen-lockfile` from the project root. Do not switch to npm or regenerate a lockfile as a workaround.
- **`pip` module is missing:** Use the virtual environment's Python executable. In a fresh venv, run `ensurepip`; if Windows blocks temporary files, fix the temporary-directory permissions before retrying.
- **FastAPI startup reports database role verification failure:** Do not bypass the startup guard. Verify that `DATABASE_URL` points to the intended local database and uses the restricted `billcraft_app` role.
- **Connection refused or database health fails:** Confirm the local PostgreSQL service is running, the selected local database exists, and its schema is already prepared. This guide does not create databases or run migrations.
- **PDF generation reports a missing browser executable:** Install the pinned Playwright Chromium browser with the virtual environment's `playwright.exe install chromium` command.
- **CORS or API proxy errors:** Keep both services on the local URLs above and configure `VITE_API_PROXY_TARGET` for the Vite process. Do not expose database or Storage credentials to the browser.
- **The app unexpectedly reaches Supabase:** Stop it immediately. The existing `backend/.env` is Supabase-targeted; process-level local overrides must be in place before Uvicorn starts.

## 8. Stop the development servers

Press `Ctrl+C` in the Vite terminal and in the Uvicorn terminal. Each server runs independently.

## 9. Current preparation status

- Backend requirements: already present at the pinned versions; no dependency versions were changed.
- Frontend requirements: not installed because Bun is absent and the package registry request could not complete in this environment. No npm fallback was used.
- Playwright Chromium: not installed; PDF rendering requires this browser download.
- Database: no local database was verified, no Supabase connection was made, and no migration or database operation was run.
- Project files: this guide is the only project file added for this task. No package manifest, lockfile, `.env`, source code, or deployment configuration was changed.

**Local readiness:** Not ready to launch the FastAPI-backed application safely in this environment yet. Install the frontend dependencies, provision or identify a prepared local/disposable PostgreSQL database, set process-level local configuration so FastAPI cannot select the existing Supabase target, and install Playwright Chromium if PDF generation is needed.
