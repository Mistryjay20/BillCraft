# BillCraft Runtime Architecture Review

**Review date:** 2026-12-02  
**Scope:** Read-only source/configuration investigation of the main BillCraft project. The separate `billcraft-supabase-security-prototype/` is not part of this runtime review except where explicitly noted.  
**Change made:** This review document only.

## 1. Executive summary

The production-oriented application path is React/Vite → FastAPI → SQLAlchemy/psycopg → PostgreSQL, with optional local/Supabase/S3 storage and Playwright PDF generation. The current root development command does **not** start that path: `npm run dev` runs `tsx server.ts`, which initializes a Node SQLite database, mounts the Express API, and then adds Vite in middleware mode. The React client defaults to same-origin `/api/v1`, so ordinary root development requests reach Express/SQLite.

The FastAPI endpoint set covers the frontend’s principal API calls by route group. The Express preview is not a complete compatible implementation: source inspection found frontend-used paths missing for category CRUD, file upload/signature/read, reporting/export, public quotations, quotation transition/history/share-link/follow-up/expiry operations, template previews/version restore, payment reversal, and other routes. The setup guide’s claim that the Node runtime mirrors the exact API contract is therefore not supported by the current route source.

The repository already describes a way to connect a Vite dev server to FastAPI using `VITE_API_BASE_URL` or `VITE_API_PROXY_TARGET`, but the root package does not expose a Vite-only development script. The FastAPI path also requires local PostgreSQL, migrations, a restricted runtime role named `billcraft_app`, a separate migration connection with DDL privileges, JWT configuration, and local storage/Playwright setup. The startup role guard will prevent FastAPI from serving if the role reached through `DATABASE_URL` is not the expected restricted runtime role.

No code, package manifest, environment file, database, migration state, Supabase project, or running service was changed or accessed. No backend/frontend startup or tests were run.

## 2. Current runtime architecture

```mermaid
flowchart LR
  Browser[React + Vite frontend<br/>root src/] -->|default /api/v1| Node[Express preview<br/>server.ts]
  Node --> SQLite[(SQLite<br/>server/db.ts)]
  Node --> NodePDF[jsPDF document renderer]
  Node --> Vite[Vite middleware]

  Browser -. documented production configuration .-> FastAPI[FastAPI<br/>backend/app/main.py]
  FastAPI --> SQLAlchemy[SQLAlchemy 2 + psycopg 3]
  SQLAlchemy --> PG[(PostgreSQL)]
  FastAPI --> Storage[Storage driver<br/>local / Supabase / S3]
  FastAPI --> Chromium[Playwright Chromium]

  Prototype[Separate Supabase Auth/PostgREST prototype] -. not wired to root frontend .-> FastAPI
```

### Authoritative backend intent

`docs/PRODUCTION_DEPLOYMENT.md` describes FastAPI as the sole production backend and says the Node server is a preview runtime. FastAPI mounts its modular routers under `settings.API_V1_PREFIX` (default `/api/v1`). Its SQLAlchemy engine is built from `DATABASE_URL`; `DIRECT_DATABASE_URL` is for Alembic selection. On application lifespan startup, `verify_runtime_database_role()` validates the connected role using the runtime engine and blocks startup unless it is `billcraft_app` with the checked privilege flags disabled.

### Experimental prototype boundary

`billcraft-supabase-security-prototype/` is a separate Auth/PostgREST security experiment. The main React client does not initialize its Supabase client or call its prototype API. It remains out of the runtime path described here.

## 3. Root development startup sequence today

Verified from `package.json` and `server.ts`:

1. `npm run dev` invokes `tsx server.ts` (not `vite` and not Uvicorn).
2. `server.ts` calls `dotenv.config()` and then `initDatabase()` before accepting requests. `server/db.ts` creates a Node SQLite database at `SQLITE_DB_PATH` or its default relative data path, enables SQLite WAL/foreign keys, creates tables, and seeds demo data when the database is empty.
3. Express JSON and URL-encoded parsers are installed, then `createApiV1Router()` is mounted at `/api/v1`.
4. In non-production mode, `server.ts` creates Vite in middleware mode and attaches its SPA middleware to Express. The server listens on port `PORT` or its default and binds to `0.0.0.0`.
5. `src/config/runtime.js` defaults `API_BASE_URL` to `/api/v1`. The frontend therefore sends same-origin requests to the Express router before Vite serves the SPA.

Other root scripts:

- `npm run start` also starts `server.ts`, using Node’s experimental TypeScript stripping; it is not the FastAPI production server.
- `npm run build` builds only the Vite frontend.
- `npm run preview` serves the Vite build; it does not start FastAPI.
- `npm run lint` invokes `tsc --noEmit`.
- `npm run test:api` runs `tests/api.test.mjs`. That script explicitly deletes its isolated SQLite test database and storage directory before running the Express API suite. It was inspected but not executed.

## 4. Frontend-to-backend request flow

`src/services/api.js` is the shared request client. `apiRequest()` builds `API_BASE_URL + path`, attaches a bearer access token, attaches `X-Organization-Id` when an organization is selected, serializes JSON bodies, retries one 401 after refresh, and expects JSON success responses or a JSON `detail`/`message` error. Blob helpers handle document and report downloads; a separate helper calls public quotation paths without bearer authentication.

The Zustand auth store persists access/refresh tokens, user, organizations, and active organization in browser storage. `AuthPage.jsx` calls `/auth/login` or `/auth/register`, then stores the response as a session. The FastAPI auth service returns `accessToken`, `refreshToken`, `user`, and `organizations`; the frontend consumes those fields. FastAPI’s HTTP bearer dependency expects the access token, and its organization dependency reads `X-Organization-Id` and checks membership before binding the organization context.

The relevant Vite configuration in `vite.config.ts` adds a `/api` proxy only when `VITE_API_PROXY_TARGET` is configured. The frontend API base can instead be set to an absolute FastAPI URL with `VITE_API_BASE_URL`. These mechanisms are documented in `docs/SETUP.md`, but neither is wired by the existing root `npm run dev`, which starts Express first and mounts its API at `/api/v1`.

### Frontend endpoint groups found in source

- Authentication: `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/me`.
- Organization/workspace: `/organizations`, `/organizations/{id}/members`, `/organizations/{id}/settings`, business profile routes.
- Customers/products: CRUD, customer documents, product categories, archive/permanent-delete paths.
- Templates/designer: template CRUD, versions, duplicate, restore, preview PDF/HTML, settings and tax configuration.
- Billing: invoice/quotation list/detail/create/update/delete, issue/cancel, tax calculation, payment/reversal, quotation transition/expiry/follow-up/share links/conversion.
- Documents/files: PDF generation/download/share, file upload, signature upload and protected file retrieval.
- Public quotations: token lookup, PDF download and customer response.
- Dashboard/history/reports: dashboard, search, history, sharing history, analytics, sales/invoice/quotation/GST reports and exports.

## 5. Express/SQLite preview dependencies and limits

### Runtime files and dependencies

- Entry point: `server.ts`.
- API implementation: `server/routes.ts`.
- Persistence/bootstrap: `server/db.ts` using built-in `node:sqlite`, filesystem access and seed initialization.
- Authentication: `server/auth.ts`, `jsonwebtoken`, and `bcryptjs`.
- Tax: `server/taxEngine.ts`.
- PDF: `server/pdfGenerator.ts` using `jspdf`, `jspdf-autotable`, `qrcode`, and `jsbarcode`.
- Storage: `server/storage.ts` using Node filesystem/crypto and HTTP fetch.
- HTTP/dev hosting: `express`, `dotenv`, `vite`, and `tsx`.
- Shared schemas/templates/paper sizes: `shared/`.

The preview database uses SQLite `REAL` monetary columns and a separate schema/seed path from the PostgreSQL ORM. The Python implementation uses PostgreSQL `Numeric`/`Decimal` types and SQLAlchemy models. Auth records and document data created in the preview database are not the PostgreSQL database’s records. A user switching runtime paths may need to sign in again and will not see records created in the other database.

### Express route compatibility gaps

`server/routes.ts` contains a substantial API subset, including auth, organizations/settings, basic templates/catalog, tax, core invoice/quotation operations, documents, history, dashboard/analytics and search. Static route comparison found no Express routes for several paths called by the current frontend:

| Frontend operation | Express/SQLite source status | FastAPI source status |
|---|---|---|
| `/categories` CRUD | No matching route found; frontend calls this from `ProductsPage.jsx`. | Present in `catalog.py`; `/products/categories` alias also exists. |
| Product permanent delete | Frontend calls `DELETE /products/{id}?permanent=true`; no Express product DELETE route found. | Present in `catalog.py`. |
| Customer address subroutes | No matching address routes found. | Present in `catalog.py`. |
| Template preview HTML/PDF and version restore | No matching routes found. | Present in `templates.py`. |
| `/files/upload`, `/files/signature`, `/files/{id}` | No matching routes found. | Present in `files.py`. |
| Invoice payment reversal | No matching reverse route found; Express has payment recording. | Payment list, record and reverse routes are present in `billing.py`. |
| Quotation lifecycle details (`transition`, `cancel`, `history`, `follow-up`, share-link CRUD, `process-expired`) | No matching routes found; Express has a smaller list/create/get/issue/convert subset. | Present in `billing.py`. |
| Public quotation access/PDF/response | No matching public quotation routes found. | Present in `public_quotations.py`. |
| Sharing history and report datasets/exports | Express has basic history, dashboard and analytics; no matching sharing-history, sales/invoice/quotation/GST report or export routes found. | Present in `reports.py`. |

The setup guide’s statement that Express executes the “exact” `/api/v1/` contract is contradicted by the current route inventory. Unmatched requests may continue through Express middleware to the Vite SPA handler instead of returning the expected API JSON error; exact fallback behavior was not runtime-tested.

## 6. FastAPI/PostgreSQL implementation and dependencies

### Entry point and router map

- ASGI application: `backend/app/main.py`, object `app`.
- Router aggregator: `backend/app/api/v1/router.py`, mounted at `/api/v1`.
- Router modules: `health.py`, `auth.py`, `orgs.py`, `templates.py`, `catalog.py`, `billing.py`, `documents.py`, `files.py`, `reports.py`, and `public_quotations.py`.
- Database engine/session: `backend/app/core/database.py`, built from `DATABASE_URL` using SQLAlchemy and psycopg 3.
- Runtime identity check: `verify_runtime_database_role()` uses that runtime engine and rejects a non-`billcraft_app` identity or disallowed role flags during application startup.
- Auth/org context: `backend/app/core/deps.py`, custom JWT auth and membership validation.
- Migration selection: `backend/migrations/env.py` prefers an explicit non-placeholder Alembic URL; otherwise it selects `DIRECT_DATABASE_URL`, falling back to `DATABASE_URL` when direct URL is unset. Migration connections use a separate SQLAlchemy engine configured for migrations.
- Local database revisions: source files 0001 through 0008 exist. Their current applied state is unknown.

### Local dependencies

`backend/requirements.txt` declares FastAPI, Uvicorn, Gunicorn, SQLAlchemy 2, `psycopg[binary]`, Alembic, Pydantic/settings, Argon2, PyJWT, Playwright, SlowAPI, multipart handling, HTTPX, QR generation, PDF reading and spreadsheet export packages. `deployment/Dockerfile.backend` uses Python 3.11-slim, installs the requirements and Playwright Chromium, and runs as a non-root user. The container command currently runs Alembic upgrade before starting Gunicorn; this is deployment behavior, not a local-development prerequisite to run automatically.

For local FastAPI use without Supabase, the storage driver can be configured for local filesystem storage. No Supabase Storage service key is needed for that path. PDF generation still depends on Playwright Chromium and expected fonts.

## 7. Frontend-to-FastAPI compatibility assessment

### Route availability

At route level, the FastAPI router set covers all endpoint groups called by the frontend source inspected. No missing principal frontend route was identified in FastAPI. This is a static route comparison, not a proof that every request/response DTO is compatible at runtime.

### Authentication and headers

The main React client and FastAPI both use the existing custom access/refresh JWT model. Frontend requests send `Authorization: Bearer …`; token refresh sends `{ refreshToken }`; registration/login responses provide the fields consumed by the auth store. Frontend sends `X-Organization-Id`, and FastAPI resolves membership from it. This is a source-level match. It is not Supabase Auth: the prototype’s Supabase JWTs are not interchangeable with the main app’s FastAPI JWTs.

### Response and content handling

- The shared client expects JSON errors with `detail` or `message`; FastAPI errors generally use FastAPI’s `detail` format.
- Document/report download helpers expect binary responses and FastAPI provides download/export routes.
- File paths returned by FastAPI are rooted at `/api/v1/files/...`, which the frontend’s authorized-file helper maps through the configured API base.
- The frontend has no generated API types or runtime response-schema validation. Field naming and response wrapper compatibility have not been exhaustively checked for every screen.
- Express and FastAPI are independently implemented, use different databases, numeric types, authentication implementation details and route coverage. There is no executed differential contract suite proving parity.

### Missing integration for the intended local runtime

The main missing integration is startup wiring: the root package has no Vite-only command paired with FastAPI, and its current `dev` script selects the Express preview. `VITE_API_PROXY_TARGET` exists in Vite configuration, but the root development process does not directly start Vite as the top-level server; it starts Express and mounts Vite middleware after the Express router.

## 8. Required local configuration (names only)

Do not put database or server secrets in `VITE_*` values. No actual configuration values were inspected.

### FastAPI/backend names

- `ENVIRONMENT`
- `DATABASE_URL` — must connect as `billcraft_app` for normal FastAPI runtime startup.
- `DIRECT_DATABASE_URL` — local migration connection with required DDL privileges; if omitted, Alembic falls back to `DATABASE_URL`.
- `DB_SSL_MODE`, `DB_USE_POOLER` and optional pool/time-out settings.
- `JWT_SECRET`, `JWT_REFRESH_SECRET` and token lifetime settings.
- `STORAGE_DRIVER`, `LOCAL_STORAGE_DIR` for local-only storage; Storage provider settings are not needed for the local driver.
- `CORS_ORIGINS`, `TRUSTED_HOSTS`, `APP_URL` as applicable.
- Request/rate-limit/log settings such as `REQUEST_TIMEOUT_SECONDS`, `MAX_UPLOAD_REQUEST_BYTES`, `RATE_LIMIT_*`, `LOG_LEVEL`, and `LOG_FORMAT`.

### Frontend/Vite names

- `VITE_API_BASE_URL` for an absolute API base, or the default same-origin `/api/v1`.
- `VITE_API_PROXY_TARGET` for the Vite `/api` development proxy.
- `VITE_SHOW_DEMO_CREDENTIALS` is an optional dev-only display toggle; it does not start a backend.

### Preview-only names

- `PORT`, `SQLITE_DB_PATH`, and `LOCAL_STORAGE_DIR` are consumed by the Express/SQLite path. They do not configure FastAPI’s PostgreSQL engine.

The FastAPI Pydantic settings object searches root and backend `.env` locations in source. This review did not inspect those files.

## 9. Proposed authoritative development startup sequence

This is a plan only; none of these commands was run.

1. Use a dedicated disposable local PostgreSQL database, never the configured production/Supabase database. Establish a migration role and restricted `billcraft_app` runtime role with grants matching the migrations. Keep role credentials in backend-only local configuration.
2. Select one supported JS package manager and lockfile. The workspace currently has `bun.lock` but no npm lockfile; a clean `npm ci` path is not currently reproducible. Install only after approval in a separate implementation checkpoint.
3. Configure backend variable names listed above. Set local storage mode and a local storage directory. `DATABASE_URL` must reach `billcraft_app`; `DIRECT_DATABASE_URL` must reach the disposable database with migration privileges.
4. From `backend/`, apply Alembic migrations explicitly to that disposable local database. Confirm the target URL locally before applying; migration 0008 is part of source head. No production URL should be used.
5. Start FastAPI with Uvicorn from `backend/` at a loopback development address. The startup role guard should pass only with the intended `billcraft_app` runtime connection. Verify health and database health on the local instance.
6. Start the Vite dev server directly from the repository root, not through `server.ts`. Configure the Vite proxy target to the FastAPI origin while leaving API calls on same-origin `/api/v1`, or set the API base to FastAPI’s absolute URL and configure FastAPI CORS for the Vite origin.
7. Add a clearly named root script such as a Vite-only development command in a later approved change. Keep the Express/SQLite preview behind an explicit preview-only script so it cannot be selected accidentally.
8. Run the focused frontend and backend checks, then run workflow tests only against a separately created disposable PostgreSQL database. The root Node API suite is a separate SQLite test of Express; it is not evidence that FastAPI works.

### Database and migration considerations

- Migration source revisions 0001–0008 are present; live revision status is not known.
- `alembic.ini` contains a local placeholder URL. `migrations/env.py` replaces the default placeholder with the effective migration URL. Explicit CLI/test overrides can take precedence, so a test harness must reject non-test/production targets.
- If Alembic falls back to `DATABASE_URL`, migrations will attempt to use the restricted runtime role and are likely to fail due to insufficient DDL privileges. Local development should deliberately configure the direct/migration URL.
- FastAPI startup queries PostgreSQL role metadata and requires the restricted runtime role. Running against the migration role or a superuser is intentionally blocked.
- No database container is declared in `deployment/docker-compose.yml`; the documented deployment uses Supabase Cloud. Local PostgreSQL must be provisioned separately or through an approved local development environment.

## 10. Risks and blockers

| ID | Severity | Finding | Effect |
|---|---|---|---|
| RUN-01 | High | Root `npm run dev` selects Express/SQLite, not FastAPI/PostgreSQL. | Local acceptance can certify the wrong backend and database. |
| RUN-02 | High | Express does not implement several frontend-used route groups. | Features may fail in default local development even though FastAPI routes exist; unhandled API paths can fall through toward SPA middleware. |
| RUN-03 | High | FastAPI local startup depends on local PostgreSQL role provisioning and the startup role guard. | A normal local Postgres superuser URL will be rejected; migration and runtime URLs must be separated. |
| RUN-04 | High | Current DB migration/revision state and local service availability were not verified. | Startup sequence cannot be guaranteed until a disposable DB and roles are provisioned and tested. |
| RUN-05 | Medium | Root lockfile/package-manager mismatch and missing installed frontend dependencies. | Clean frontend install/build reproducibility is currently blocked. |
| RUN-06 | Medium | No executed API contract comparison between Express and FastAPI. | DTO/response differences beyond the route gaps remain possible. |
| RUN-07 | Medium | Authentication and storage are separate per runtime; SQLite demo data and FastAPI PostgreSQL data do not share users/documents. | Runtime switching can look like lost accounts/data and invalidate browser tokens. |
| RUN-08 | Medium | `server.ts` runs `dotenv.config()` and seeds local preview data; FastAPI loads settings from root/backend `.env` paths. | Two local processes can use different configuration even when launched from the same workspace. |
| RUN-09 | Medium | Production Docker command applies migrations at process startup. | Operational rollout and schema migration are coupled; local dev plan must not copy this as an automatic production practice. |

## 11. Minimal implementation plan (not performed)

1. **Checkpoint A — Define supported local run mode:** decide that FastAPI/PostgreSQL is the main application path; retain Express only under an explicit preview command. Document local prerequisites and data separation.
2. **Checkpoint B — Reproducible Vite startup:** choose npm or Bun and provide a compatible lockfile; add a Vite-only dev script and verify the configured `/api` proxy points to FastAPI. Do not modify API business logic in this checkpoint.
3. **Checkpoint C — Disposable local database setup:** provide documented role/database bootstrap for a migration role plus `billcraft_app`; configure only local URLs; apply revisions 0001–0008 to disposable local PostgreSQL; verify startup role check and health.
4. **Checkpoint D — API compatibility tests:** execute the frontend’s route list against FastAPI using isolated tests; verify authentication, organization header, DTOs, error formats, downloads/uploads and public quotation flows. Add no live service dependency.
5. **Checkpoint E — End-to-end workflow verification:** run React + FastAPI + disposable PostgreSQL + local storage through register, organization setup, customer/product, invoice/quotation, PDF, payment, history and export workflows. Guard test configuration against production URLs.
6. **Checkpoint F — Operational handoff:** clarify migration release procedure and update setup/deployment docs after the selected local path has passed. Keep production/Supabase verification separate and explicitly approved.

## 12. Exact files inspected

### Root/frontend request and startup path

- `package.json`
- `vite.config.ts`
- `src/config/runtime.js`
- `src/services/api.js`
- `src/stores/useAuthStore.js`
- `src/pages/AuthPage.jsx`
- `src/layouts/AppLayout.jsx`
- `src/components/WhatsAppShareModal.jsx`
- `src/components/DocumentPreviewRenderer.jsx`
- `src/components/ui/AuthStorageImage.jsx`
- `src/modules/dashboard/DashboardPage.jsx`
- `src/modules/templates/TemplatesPage.jsx`
- `src/modules/document-designer/TemplateDesignerPage.jsx`
- `src/modules/document-designer/DataBindingPanel.jsx`
- `src/modules/customers/CustomersPage.jsx`
- `src/modules/products/ProductsPage.jsx`
- `src/modules/invoices/InvoicesPage.jsx`
- `src/modules/invoices/CreateInvoicePage.jsx`
- `src/modules/invoices/InvoiceDetailPage.jsx`
- `src/modules/quotations/QuotationsPage.jsx`
- `src/modules/quotations/CreateQuotationPage.jsx`
- `src/modules/quotations/QuotationDetailPage.jsx`
- `src/modules/quotations/PublicQuotationPage.jsx`
- `src/modules/history/BillHistoryPage.jsx`
- `src/modules/history/SharingHistoryPage.jsx`
- `src/modules/reports/ReportsPage.jsx`
- `src/modules/settings/UsersPage.jsx`
- `src/modules/settings/SettingsPage.jsx`
- `src/modules/form-builder/FormDesignWorkspace.jsx`
- `src/modules/form-builder/DynamicFormRenderer.jsx`

### Express/SQLite preview

- `server.ts`
- `server/routes.ts`
- `server/db.ts`
- `server/auth.ts`
- `server/storage.ts`
- `server/pdfGenerator.ts`
- `server/taxEngine.ts`
- `tests/api.test.mjs` (read only; not executed)

### FastAPI/PostgreSQL and setup

- `backend/requirements.txt`
- `backend/alembic.ini`
- `backend/migrations/env.py`
- `backend/migrations/versions/0001_initial_schema.py` through `0008_owner_role_authorization.py` (inventory/source references; no migration executed)
- `backend/app/main.py`
- `backend/app/core/config.py`
- `backend/app/core/database.py`
- `backend/app/core/deps.py`
- `backend/app/core/security.py`
- `backend/app/core/rls.py`
- `backend/app/models/entities.py`
- `backend/app/api/v1/router.py`
- `backend/app/api/v1/auth.py`
- `backend/app/api/v1/orgs.py`
- `backend/app/api/v1/templates.py`
- `backend/app/api/v1/catalog.py`
- `backend/app/api/v1/billing.py`
- `backend/app/api/v1/documents.py`
- `backend/app/api/v1/files.py`
- `backend/app/api/v1/reports.py`
- `backend/app/api/v1/public_quotations.py`
- `backend/app/api/v1/health.py`
- `backend/app/services/auth_service.py`
- `backend/app/services/org_service.py`
- `backend/app/services/document_service.py`
- `backend/app/services/report_service.py`
- `backend/app/services/export_service.py`
- `deployment/Dockerfile.backend`
- `deployment/docker-compose.yml`
- `docs/SETUP.md`
- `docs/ENVIRONMENT_CONFIGURATION.md`
- `docs/PRODUCTION_DEPLOYMENT.md`
- `docs/API_CONTRACT.md`
- `BILLCRAFT_FULL_PROJECT_AUDIT.md`

No `.env` file was inspected. Environment variable names above were taken from source/documentation only; no values are included.

## 13. Completion

This review establishes the source-level runtime paths and the main route compatibility differences. FastAPI is a feasible authoritative local backend, but the current root dev command is not wired to it and the local database/role prerequisites have not been established here. The minimal plan above is awaiting approval. No application code, package manifest, environment file, database, migration or deployment configuration was modified.
