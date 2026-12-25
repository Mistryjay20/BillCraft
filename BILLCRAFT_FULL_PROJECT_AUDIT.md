# BillCraft Full Project Reassessment and Technical Audit

**Audit date:** 2026-12-02  
**Scope:** Read-only assessment of the main BillCraft workspace and the separate Supabase security prototype. The only project file created for this audit is this report.

## 1. Executive summary

BillCraft is a substantial invoicing application with a broad React interface, a FastAPI/PostgreSQL implementation, a Playwright document pipeline, and an older Express/SQLite implementation retained in the same workspace. Source code covers most requested business functions, and there are focused tests for tax calculations, catalog data, invoice and quotation workflows, document rendering, reports, request limits, and security controls.

The product is **not ready for a safe initial SaaS release**. The main blockers are not a lack of screens; they are conflicting runtime paths, a database authorization trust gap, unsafe invitation credential defaults, unknown live migration/role/policy state, and missing present-day frontend build or full workflow verification. The experimental Supabase Auth + PostgREST prototype remains separate and is not the application’s authentication or data plane.

The audit found **21 capability areas** under the breakdown in Section 5: **5 implemented in source with corresponding focused test coverage, 14 partial, and 2 missing**. “Implemented” describes code and tests, not live deployment or legal compliance. Four safe main-app foundation tests and the prototype checks executed during this audit passed; end-to-end application tests were intentionally not run because project fixtures can migrate and truncate a database or load application configuration from `.env`.

### Release decision

**NO-GO for an initial public SaaS release.** At minimum, select and verify one authoritative development/runtime path; close or explicitly accept the GUC-based database identity weakness; replace the invitation default-password flow; verify the deployed database state and current release configuration; then pass repeatable frontend builds and isolated end-to-end tests.

## 2. Scope, evidence, and project separation

### Main application

The workspace root is the main BillCraft project. It contains `src/`, `backend/`, `server/`, `shared/`, `deployment/`, `desktop/`, `scripts/`, `docs/`, and a root frontend package manifest. The authoritative architecture described by deployment documentation is a React/Vite browser application backed by FastAPI, SQLAlchemy, PostgreSQL/Supabase, and private Storage.

### Experimental security prototype

`billcraft-supabase-security-prototype/` is a separate project with its own `frontend/`, `backend/`, `sql/`, and `docs/`. It validates Supabase Auth, token forwarding to PostgREST, and `auth.uid()`-based RLS. Its pending membership RPC is explicitly unimplemented. It must not be counted as functionality integrated into BillCraft.

### Evidence labels used below

- **Verified source:** inspected in the current workspace.
- **Local test:** a non-live test executed during this audit.
- **Historical checkpoint:** reported in earlier project work, not revalidated in this audit.
- **Unknown:** would require a live database, production host, secret configuration, browser build, or other restricted action.

No `.env` file was opened, parsed, or printed. No live Supabase/database connection, migration, database write, Docker startup, deployment, dependency installation, or source edit was performed.

## 3. Actual architecture and technology stack

### Current code structure

```mermaid
flowchart LR
  UI[React 19 + Vite SPA<br/>root src/] --> API[/api/v1/]
  API -->|documented production path| FA[FastAPI]
  FA --> ORM[SQLAlchemy 2 + psycopg 3]
  ORM --> PG[(PostgreSQL / Supabase Cloud)]
  FA --> ST[Supabase Storage or local/S3 driver]
  FA --> PDF[Playwright Chromium]
  UI -->|root npm run dev/start path| EX[Express preview server]
  EX --> SQ[(Node SQLite database)]
  PROTO[Separate security prototype] -. not integrated .-> AUTH[Supabase Auth + PostgREST]
```

**Important split:** the root `package.json` uses `tsx server.ts` for `npm run dev`; `server.ts` initializes `server/db.ts` and mounts `server/routes.ts`, which use Node’s synchronous SQLite API and seed sample data. The frontend defaults its API base to `/api/v1`, so that root development path reaches the Express implementation. Deployment docs instead designate FastAPI/PostgreSQL as the sole production backend and call the Node server a preview runtime. This means everyday local UI use can exercise a different implementation and database from production. Treat the two code paths as separate products until the development path is deliberately aligned.

### Declared and locally observed versions

| Component | Current evidence |
|---|---|
| Frontend | React `^19.0.1`, Vite `^8.3.0`, React Router `^7.18.5`, JavaScript/JSX with TypeScript config present. Frontend packages are declared, but `node_modules` is absent, so installed frontend versions and a build were not verified. |
| Legacy Node runtime | Express `^4.21.2`, `tsx`, `bcryptjs`, `node:sqlite`, plus a shared JS tax engine. Root `npm run start` uses Node’s experimental TypeScript stripping. |
| Backend | FastAPI, SQLAlchemy 2, psycopg 3, Alembic, Pydantic settings, Argon2, PyJWT, Playwright, SlowAPI, `python-multipart`, and export libraries. |
| Backend local interpreter/packages | Python 3.12.7; FastAPI 0.115.6, SQLAlchemy 2.0.36, psycopg 3.2.3, Alembic 1.14.0, Playwright 1.49.1, argon2-cffi 23.1.0, PyJWT 2.10.1, Uvicorn 0.34.0. `pip` is unavailable as a module in this virtual environment; versions were read from installed package metadata. |
| Deployment image | `deployment/Dockerfile.backend` declares Python 3.11-slim, so local and image interpreter versions differ. |
| Database | FastAPI ORM and migrations target PostgreSQL; the Node preview uses SQLite. Migration source defines 25 ORM tables. The actual live database version and applied revision were not checked. |
| Desktop | Tauri 2 wrapper exists but `desktop/README.md` says it is postponed and excluded from current SaaS release. |

### Documentation and lockfile drift

- Root `README.md` is still a generic AI Studio/Gemini starter document, not a BillCraft setup guide.
- `docs/ARCHITECTURE.md` describes 20 tables; current ORM and migration-source checks identify 25.
- Production documentation describes FastAPI as authoritative, but normal root development starts the Express/SQLite preview.
- Root `package.json` and `bun.lock` exist, but there is no `package-lock.json`, no `node_modules/`, and Bun is not installed. Documentation instructs `npm ci`, which cannot run from this repository state without a compatible npm lockfile.
- Phase audit documents are historical snapshots. Findings and planned work in those reports should not be treated as current status without comparing them with source; several features they describe as missing now have endpoints/tests, while some old deployment/security statements are superseded or conflicting.
- The workspace has no `.git` directory, so current branch, working-tree status, and commit history are unavailable.

## 4. Project map

| Directory/file | Role and audit notes |
|---|---|
| `src/` | React SPA, stores, shared API client, business screens, designer, form builder, reports, history, and settings. |
| `backend/app/` | FastAPI routers, Pydantic DTOs, SQLAlchemy models, repositories, services, RLS context, storage, PDF renderer, and validation. |
| `backend/migrations/versions/` | Eight forward migration files, revisions 0001–0008. Local source head is 0008; live application status is unknown. |
| `server/`, `server.ts`, `shared/` | Separate Express/SQLite preview implementation, Node tax engine, storage and PDF helpers, shared template definitions. Duplicates substantial functionality. |
| `deployment/` | Backend Dockerfile, Compose example, Gunicorn config, Nginx example. These describe a possible deployment; no active host configuration was inspected. |
| `desktop/` | Tauri wrapper, explicitly postponed. |
| `docs/` | Setup, API contract, deployment, operations and Phase 2–10 audit records. Some are stale or inconsistent with source. |
| `billcraft-supabase-security-prototype/` | Isolated experimental Auth/PostgREST design; not imported by root application. |

## 5. Module-by-module implementation status

The totals below use **21 capability areas**. Fully implemented means the main source has a coherent implementation and focused tests exist; it does not mean the feature was deployed or passed a live end-to-end test.

| Module | Implementation | Backend | Frontend | Database | Tests | Known issue / dependency |
|---|---|---|---|---|---|---|
| Registration and login | Partial | Present | Present | Present | Integration tests exist; not run | Custom HS256 JWT, Argon2 passwords and refresh rotation are implemented. No email verification or managed password recovery was verified. |
| User profile | Missing | Read-only `/auth/me` only | No profile-edit workflow found | User fields exist | Missing | Profile editing/deactivation APIs and user lifecycle are not implemented in the inspected route set. |
| Organization onboarding and switching | Partial | Create/list/context APIs | Organization state is persisted in the auth store | Organizations/memberships | Integration coverage exists; not run | Switching uses persisted `activeOrgId`/header and server membership validation. Complete UI and production cross-org verification not run. |
| Members, invitations, roles | Partial | Invite/list/role APIs | Management screen | Membership and audit tables | Mock/service tests exist | DTO defaults new invite password to a shared value; no distinct invitation token, email acceptance or forced password setup. App-level Owner rules exist, but DB authorization context remains forgeable. |
| Business settings and tax profile | Partial | Profile/settings APIs | Settings UI | Business profile/settings tables | Some workflow coverage; not run | GSTIN/state validation and config exist; tax/jurisdiction correctness and legal compliance require domain review. |
| Customer management | Implemented | CRUD, addresses, related documents | Customer screens | Customer/address tables | Phase 3 tests present | Persistence and full UI workflow not rerun in this audit. |
| Product and category management | Implemented | CRUD, archive, categories | Product screens | Product/category tables | Phase 3 tests present | Persistence and full UI workflow not rerun in this audit. |
| Tax/GST calculation | Implemented | Decimal tax service/config API | Invoice/quotation forms consume tax | Tax breakdown fields | Pure and workflow tests present; foundation tax cases passed | No tax/legal certification, portal integration, e-invoicing, or e-way bill submission verified. |
| Invoice lifecycle | Implemented | Draft/edit/issue/cancel/delete-draft, sequence and immutable snapshot logic | List/create/detail/edit | Invoice/items/sequence/tax tables | Phases 6/10 tests present; not run | Depends on org settings, customer/product, template, tax and PDF modules. |
| Quotation lifecycle/public response | Implemented | Draft, issue, transition, expiry, response, share/revoke, conversion | Quotation, detail and public pages | Quotations, share links, response/history tables | Phase 8/10 tests present; not run | Public token path and expiry/revocation logic are present; deployed policy state is unknown. |
| Template designer/versioning | Partial | CRUD, preview, version history/restore | Konva designer and template UI | Templates and versions | Phase 4 tests present; not run | Complex visual behavior and PDF parity are not browser-verified; old audit records identify rendering/interaction edge cases. |
| Dynamic form builder | Partial | Schema/form validation and submission snapshot logic | Builder and runtime renderer | Form definitions within template versions; attachment rows | Phase 5 tests present; not run | Some nested/repeating/conditional controls remain incomplete or need end-to-end parity checks; builder and rendered document binding are complex. |
| PDF generation and download | Partial | Playwright renderer, storage persistence and download | Preview/download controls | `document_files` metadata and storage object | Phase 7/10 tests present; not run | Chromium installation, fonts, large documents, and real private Storage are deployment dependencies not verified here. |
| Payments and reversals | Partial | Record, idempotency, reverse, invoice status recomputation | Invoice detail controls | Payment ledger and audit rows | Phase 6/9/10 tests present; not run | Manual payment recording only; no payment processor, bank reconciliation, or accounting certification. |
| Customer ledger | Partial | Derived from invoices/payments/history queries | Customer detail documents | Derived from related records | Phase 9/10 workflow tests present; not run | Not a separate immutable double-entry ledger; accuracy under all reversal/partial-payment edge cases requires E2E verification. |
| Document/history and share tracking | Partial | Unified history and share event APIs | History/sharing screens | Audit, status history, share tables | Phase 9 tests present; not run | WhatsApp endpoint prepares a URL and records activity; it does not send a message or attach a PDF automatically. |
| Business reports and analytics | Partial | Dashboard, sales, invoice, quotation, GST, analytics | Dashboard and reports screens | Query-backed | Phase 9/10 tests present; not run | Large-data query performance, report definitions and production exports are unverified. |
| CSV/XLSX/PDF exports | Partial | Server export service | Download actions | Query-backed | Phase 9/10 tests present; not run | Requires output correctness, locale and size limits to be tested on representative data. |
| File uploads/attachments/storage | Partial | Upload/signature/download with org ownership checks | Form/document upload and authorized image paths | File metadata + object store | Mocked Storage tests exist; not run in this audit | Service-role key is used server-side; actual bucket, policy and live Storage configuration are unknown. |
| Tenant isolation | Partial | Org dependencies, tenant repositories, RLS context | Sends organization header | RLS policies in 0006/0007 source | Mock/source tests and prior live reports exist; not reverified | Policies trust app-controlled custom GUCs, so the database role can forge the claimed identity if its credential is used directly. |
| Outbound customer notification delivery | Missing | No provider-backed delivery flow found | WhatsApp handoff only | Share event records | Missing | WhatsApp Web URL requires the user to manually attach the PDF; no email/SMS/WhatsApp delivery provider is integrated. |

**Count:** 5 implemented, 14 partial, 2 missing.

## 6. End-to-end workflow audit

| Workflow | Source-level result | Limitation / verification status |
|---|---|---|
| Register → organization → business setup | Supported in FastAPI registration service; registration creates the first Owner, business profile, settings and default template. Additional organization creation exists. | Test suite includes this flow, but no current DB-backed run was made. Email verification is absent. |
| Customer + product → invoice | Backend catalog, tax and billing services and React forms are wired. | Root dev currently points to Express/SQLite; production is documented as FastAPI/PostgreSQL. Each path must be verified separately. |
| Draft → edit → issue | Supported; issued snapshots are intended to be immutable. | Integration tests exist but were not run because fixtures migrate/truncate a database. |
| Generate PDF → download → share | Generate/download routes and persistent file metadata are present. WhatsApp helper prepares a message URL. | Not an automatic send: the user manually downloads/attaches the PDF. Chromium and active storage not verified. |
| Create quotation → share → respond | Public share token, PDF, response and revocation routes exist. | Current RLS deployment and public token behavior were not live-checked. Public route token appears in URL, mitigated in application route-template logging and Gunicorn access logging config. |
| Record payment → update invoice → ledger | Payment/reversal services and invoice payment status queries exist. | No payment gateway; transaction workflow tests not run; ledger is derived, not a complete double-entry accounting subsystem. |
| Multiple documents → history/reports/exports | History/report/export code and UI exist. | Database-backed tests and performance checks are pending. |
| Invite → accept → set password → assign role | **Not supported as a secure invitation lifecycle.** | Existing invite operation can create a user immediately with a default password; no invite token/acceptance endpoint or forced credential setup was found. |
| Multiple organizations with isolation | Membership-scoped API dependencies and RLS source exist. | Current context is set through custom GUCs. It is adequate as defense-in-depth against ordinary API mistakes only if the DB credential is trusted; it is not an authenticated database identity boundary against direct use of that credential. Live status unknown. |

## 7. Phase 1–9 implementation and verification

| Phase | Current assessment |
|---|---|
| Phase 1: foundation | Frontend/backend structure, API services, models and calculations exist. No standalone Phase 1 report was identified. Root README is obsolete. Four foundation tests passed in this audit. |
| Phase 2: API parity | `docs/PHASE_2_API_PARITY.md` claims 49/49 endpoints at its audit point. Current modular FastAPI routes cover auth, orgs, templates, catalog, billing, documents, files, public quotation and reports. This is source-level evidence, not a live API parity check. |
| Phase 3: master data | Customer, address, product and category repositories/routes/UI are present; PostgreSQL integration tests exist. Tests were not run because their fixture applies migrations and truncates the test database. |
| Phase 4: document designer | Designer, templates, preview endpoints and version restore exist now. The old audit identifies visual/behavioral items; browser build/render verification remains pending. |
| Phase 5: dynamic forms | Builder, schema validation and runtime form renderer exist. `docs/PHASE_5_FORM_BUILDER_AUDIT.md` records incomplete nested/repeating behavior and validation concerns; current source adds some schema checks, but a full UI/server parity test was not run. |
| Phase 6: billing workflows | Invoice/quotation creation, snapshots, issue/cancel, payment and conversion code exist with tests. The phase audit is historical; comprehensive workflow tests are present but were not run due DB-mutating fixtures. |
| Phase 7: document engine | HTML renderer, Playwright PDF renderer, page/template schema, file persistence and download paths exist. Pure HTML/security foundation checks passed; real Chromium and storage paths were not exercised. |
| Phase 8: quotation lifecycle | Quotation status history, public share, customer responses, expiration, conversion and UI routes exist. Integration verification is pending. |
| Phase 9: history/reporting | History/sharing, dashboard, analytics, report and CSV/XLSX/PDF export services and UI exist. Phase 9 audit predates these additions; data-integrity/performance tests are pending. |

## 8. Phase 10 security and deployment status

| Control | Source implemented | Automated tests | Live/deployment status |
|---|---|---|---|
| Runtime DB role | `verify_runtime_database_role()` checks exact `billcraft_app` identity and denies superuser, BYPASSRLS, DB-create and role-create flags at FastAPI startup. Uses runtime engine. | Mocked role tests exist. | Current role attributes and whether current deployment starts successfully were not checked. |
| Alembic URL | `migrations/env.py` and engine builder prefer `DIRECT_DATABASE_URL`; runtime engine uses `DATABASE_URL`. | Config tests exist. | No migration command was run; current applied revision is unknown. |
| Migrations 0001–0008 | Eight files exist, latest local source revision 0008. 0006/0007 define table RLS/grants/helpers; 0008 adds Owner/deactivation trigger guards. | 0008 tests include service mocks and source-text assertions. | 0008 application status is unknown. No PostgreSQL trigger behavior was verified in this audit. |
| RLS tenant context | FastAPI transaction-local context uses `set_config(..., true)` for org/user/mode/token hash; session hook reapplies context; requests clear context. | Live-RLS test sources exist. | **Critical design gap:** custom GUC values are caller-controlled by a connection authenticated as `billcraft_app`. 0007 policies derive identity from those values, so direct SQL using the runtime credential can claim another actor/org. No signed context or integrated Supabase Auth/PostgREST path exists in main app. |
| Owner-role authority | Service layer locks organization row, rechecks actor, protects final active Owner, restricts Owner promotion/demotion; migration adds trigger guards. | Ten focused tests include mocked behavior and static migration checks. | Trigger enforcement and concurrent PostgreSQL behavior are not verified. GUC-based actor identity remains forgeable. |
| JWT/passwords | Main app uses HS256 access/refresh JWTs, Argon2 password hashes, hashed refresh-token records, rotation/replay handling. | Source and E2E test cases exist. | Current secrets/config and production tokens not inspected; token persistence is browser local storage (XSS exposure trade-off). No email verification/password reset. |
| Invitations | Owner/Admin endpoint and role controls exist. | Unit tests cover role restrictions. | Shared default invite password remains in DTO; no secure invite acceptance lifecycle. High priority. |
| Request logging | Route-template logging avoids raw public token paths; Gunicorn access logging is disabled. | Proxy/log tests exist. | Actual reverse proxy/access logs are unknown. |
| Request-size protection | Global 10 MiB ASGI limit, two body-processing slots per worker, 5 MiB attachment and 2 MiB signature limits; timeout logic sets HTTP/1 close when body incomplete. | Seven focused middleware tests exist. | No stress/load testing; process memory remains dependent on parser, body and endpoint allocations. |
| Storage | Server-side Storage driver uses service-role key, validates bucket privacy on health checks, org-scopes object keys and checks file ownership. | Mocked HTTP/storage isolation tests exist. | Bucket privacy, size/MIME settings and current grants are not revalidated. |
| Proxy/deployment | Compose binds backend port to loopback; Gunicorn trusts explicit forwarded proxy ranges and disables raw-target access logs; Nginx example overwrites forwarded IP, limits body size, configures HTTPS/security headers and report-only CSP. | Config/proxy tests exist. | Nginx example is not proof of active deployment. CDN upstream real-IP configuration, cPanel/GoDaddy deployment, TLS, ports and logs require manual host verification. |
| Supabase Auth/PostgREST prototype | Separate prototype supports async JWKS retrieval, fixed asymmetric allowlist, project host/key checks, user JWT forwarding, and SQL using `auth.uid()`. | 18 backend passed/13 crypto skipped and 5 frontend config tests passed in this audit. | Not integrated; real cryptographic tests skipped because `cryptography` is unavailable. Membership RPC remains pending. No disposable Supabase integration run. |
| Controlled RPC functions | None integrated into main app; prototype has a pending RPC placeholder only. | None for deployed functions. | Missing. |

**Historical distinction:** earlier checkpoints reported live database connection identities and storage settings. They are not treated as current facts. No current live database or hosting inspection was made.

## 9. Testing and quality results

### Commands/checks executed

| Check | Result |
|---|---|
| `backend/.venv/Scripts/python.exe app/tests/test_foundation_stdlib.py` | First attempt failed with `ModuleNotFoundError: app` because the backend root was not on `PYTHONPATH`. Rerun with `PYTHONPATH=.` passed: **4 tests passed**. These cover pure tax/renderer/migration-source checks and do not connect to a database. |
| Prototype backend `python -m pytest -p no:cacheprovider -q -rs tests` | **18 passed, 13 skipped**. Mocked/no database tests. Skips are RSA/signature tests requiring `cryptography` (valid signature, invalid signature, invalid claims, `nbf`, missing required claims). Do not interpret skipped cryptographic coverage as verified. |
| Prototype frontend `npm run test:config` | **5 passed** using Node built-in tests and synthetic configuration. |
| Version inventory | Python 3.12.7 and installed backend package versions recorded in Section 3. |
| Frontend build/lint | Not run: no root or prototype `node_modules/`; no dependency installation permitted. |
| Nginx syntax test | Not run: Nginx is not installed. Docker is installed but was not started and no images were pulled. |

### Tests intentionally not run

- Root FastAPI integration tests: inspected fixtures show default/test PostgreSQL setup, Alembic upgrades and `TRUNCATE ... CASCADE`; running them would violate the audit’s no-migration/no-database-write requirements.
- Stage 2 RLS and Storage “live” tests: explicitly connect to or mutate Supabase/database state; not run.
- Root Node API tests: import the SQLite preview server/database, whose initialization creates tables and seed data; not run.
- Owner-role unit tests: although their fake repository is isolated, importing main application configuration can read `.env` through Pydantic settings; not run under the no-`.env` restriction.
- Full Playwright/browser workflows and real Storage checks: would require dependencies/services not verified as present and could access configured services.

### Test quality interpretation

There are 19 Python test files under the main backend and one root Node API test file, plus a separate prototype test set. Many root tests are substantive workflow tests but are PostgreSQL-backed; source/mocked security tests do not prove deployed RLS or trigger behavior. The 0008 source-text tests prove that expected SQL text exists, not that PostgreSQL executes it correctly.

## 10. Technical debt and prioritized risks

| ID | Severity | Finding and impact |
|---|---|---|
| AUD-P0-01 | Critical | **Database identity is not cryptographically bound.** `backend/app/core/rls.py` writes caller-selected custom settings and migration 0007 reads them as identity. A user with the `billcraft_app` connection credential can set these GUCs in direct SQL and impersonate tenant/user context. RLS is not an independent defense against compromise/misuse of that credential. Main app has not moved to verified Supabase Auth/PostgREST. |
| AUD-P0-02 | Critical | **Runtime split causes test/development drift.** Root `npm run dev/start` uses Express/SQLite while deployment docs call FastAPI/PostgreSQL authoritative. A feature can appear to work on one path and fail or behave differently on the other; SQLite uses floating-point REAL monetary columns while PostgreSQL models use Decimal/Numeric. |
| AUD-P0-03 | High | **Invitation default credential.** `MemberInviteRequest.password` defaults to a shared password. New invited accounts may be created with it; no invite acceptance/token/forced password reset or email verification is present. This enables account takeover if default is known or reused. |
| AUD-P0-04 | High | **Live security posture unknown.** Current migration head, `billcraft_app` privileges, RLS/policy coverage, Storage bucket, grants, network restrictions and active hosting configuration have not been reverified. |
| AUD-P0-05 | High | **Deployment applies migrations on application startup.** Dockerfile CMD invokes `alembic upgrade head` before Gunicorn. Startup can apply schema changes automatically and multiple replicas/restarts can couple deploy availability to migration behavior. Prefer an explicit controlled release migration step after reviewed backups. |
| AUD-P1-01 | High | **Frontend credentials use local storage.** Zustand persists access and refresh JWTs in browser storage; XSS could exfiltrate them. CSP is report-only in example deployment. Evaluate HttpOnly/SameSite cookie/session design or document threat trade-off. |
| AUD-P1-02 | High | **Invitation/member lifecycle incomplete.** No self-profile update, user deactivation, invitation accept/revoke/expiry or credential recovery flow found. Owner preservation does not cover an unavailable user/account recovery process. |
| AUD-P1-03 | High | **No repeatable frontend dependency install/build in current checkout.** No `node_modules`, no npm lockfile, only `bun.lock`; Bun absent. `npm ci` in docs is not supported by the current files. This blocks reproducible UI verification/deployment. |
| AUD-P1-04 | Medium | **Competing tax engines and persistence semantics.** FastAPI Python Decimal engine and legacy Node engine are duplicated; SQLite uses `REAL`. Differences can affect rounding, snapshots and legal document totals. |
| AUD-P1-05 | Medium | **Documentation drift.** Generic root README, 20-table architecture statement versus 25 current ORM tables, and conflicting descriptions of runtime DB role/Data API/RLS make setup and operations error-prone. |
| AUD-P1-06 | Medium | **External notifications are manual.** WhatsApp flow logs an event and opens a prefilled chat; PDF attachment and delivery are manual. No email/SMS delivery provider or delivery status/retry is implemented. |
| AUD-P1-07 | Medium | **Owner guard not PostgreSQL-verified.** Service tests are mocked and trigger source checks are text-based. Lock ordering, concurrent last-owner updates, deactivation, function ownership, EXECUTE grants and rollback need disposable PostgreSQL verification before relying on migration 0008. |
| AUD-P1-08 | Medium | **No current end-to-end/browser build evidence.** Root UI build, TypeScript lint, React runtime and production FastAPI-backed workflow were not verified in this environment. |
| AUD-P2-01 | Low/Medium | **Desktop packaging is stale/postponed.** Tauri wrapper and configuration remain but are expressly excluded from the SaaS release; keep out of release scope until separately maintained. |
| AUD-P2-02 | Low/Medium | **Potential unused/legacy dependencies and starter artifacts.** Root manifest includes Gemini/Express/SQLite-related packages and starter branding/docs; dependency use was not fully measured. Remove only after runtime-path decision and dependency graph review. |

## 11. MVP readiness assessment

| Question | Assessment |
|---|---|
| Can a new user register? | **Source: yes.** FastAPI creates a user, org, Owner membership, profile, settings, default template and tokens. Actual live DB/app state not verified. No email verification. |
| Can a user create/configure an organization? | **Source: yes, partial.** Create/list/settings/profile operations exist. Complete production and org switching tests are pending. |
| Manage customers and products? | **Source: yes.** CRUD/catalog routes and screens are present; DB-backed tests exist but were not run. |
| Create jurisdiction-appropriate invoices? | **Tax calculations: present. Compliance: unverified.** GST calculations and fields exist, but no legal review, e-invoice/IRN submission or tax authority validation was evidenced. |
| Generate/download professional PDFs? | **Source: yes, conditional.** Playwright renderer and download paths exist; actual Chromium/font/storage deployment is unverified. |
| Manage quotations? | **Source: yes.** Lifecycle, public sharing, customer response, history and conversion are implemented. Live access and DB state not verified. |
| Record/track payments? | **Source: yes, manual.** Record, reverse and status/ledger logic exist; no payment gateway or bank sync. |
| History and reports? | **Source: yes.** History, analytics, exports and dashboard routes/UI exist; current dataset behavior/performance unverified. |
| Tenant isolation? | **Partial / release blocker.** API membership checks and RLS source exist; raw GUC identity is forgeable by direct DB sessions. Current deployed policies unknown. |
| Deployable? | **Not proven.** Deployment templates exist but frontend build/install path is incomplete and actual hosting config is unknown. Docker auto-migrates on startup. |
| Safe initial release? | **No.** Resolve AUD-P0-01 through AUD-P0-05 and complete isolated end-to-end/deployment verification. |

**Overall:** BillCraft is close in feature breadth, but not close enough in verified release readiness. It is a feature-rich implementation with clear path to an MVP, not a currently validated SaaS release.

## 12. Prioritized remaining-work roadmap

| Task | Priority | Description / why | Affected areas | Dependencies | Acceptance criteria | Verification | Complexity |
|---|---|---|---|---|---|---|---|
| BC-P0-01 | P0 | Select one authoritative backend for local development and remove ambiguity between FastAPI/PostgreSQL and Express/SQLite. | `package.json`, `server.ts`, `docs/SETUP.md`, `vite.config.ts`, API base config | Product decision on legacy preview support | Documented dev command runs React against FastAPI; preview backend is clearly isolated or excluded. | Fresh local run with API smoke workflow against disposable DB. | Medium |
| BC-P0-02 | P0 | Close tenant identity trust gap or explicitly design a verified database boundary. | `backend/app/core/rls.py`, 0007/forward migrations, FastAPI DB path; prototype integration | Select Supabase Auth/PostgREST path or independently verified signed/controlled DB operations | Compromised/forged raw GUC cannot read/write another tenant; RLS remains enabled and no BYPASSRLS app role. | Disposable PostgreSQL/Supabase project adversarial tests, including direct GUC spoof. | Large |
| BC-P0-03 | P0 | Remove shared invite credential; implement expiring, hashed, single-use invitation acceptance and user-set password. | `backend/app/schemas/dto.py`, `org_service.py`, auth routes, `UsersPage.jsx`, migrations/docs | Auth/email delivery decision | No new invited account can authenticate using a shared/default password; invitation bound to email/org/role, expires and revokes. | API tests for replay, email mismatch, expiry, revoke, role abuse and password establishment. | Large |
| BC-P0-04 | P0 | Verify current deployed DB role, grants, RLS coverage/policies, migration revision, Storage settings and host configuration using an approved read-only/live checklist. | Operations runbook, Supabase/hosting panel | Disposable/current staging access and approval | Evidence recorded for exact deployed project and release; no production write required. | Read-only catalog/health checks and hosting-panel inspection. | Medium |
| BC-P0-05 | P0 | Separate schema migrations from web process startup. | `deployment/Dockerfile.backend`, `docker-compose.yml`, release docs | Deployment pipeline decision | Migration runs once as controlled release job; backend starts only after migration success and rollback/backup plan exists. | Container config validation and staging release rehearsal. | Medium |
| BC-P1-01 | P1 | Restore reproducible frontend toolchain and build/lint. | `package.json`, lockfile strategy, CI docs | Choose npm or Bun | Checked-in compatible lockfile and CI install/build/lint pass from clean checkout. | `npm ci` or `bun install --frozen-lockfile`, build and lint. | Small/Medium |
| BC-P1-02 | P1 | Run complete E2E workflows against a dedicated disposable PostgreSQL database. | Backend/frontend tests | BC-P0-01, isolated DB | Register → org → catalog → invoice/PDF/payment/report and quotation/share/respond all pass. | CI isolated Postgres; test DB guard rejects any URL not explicitly marked test. | Large |
| BC-P1-03 | P1 | Verify owner guard with real PostgreSQL and concurrent transactions; correct ownership/grants if needed. | Migration 0008, org services, owner tests | Dedicated PostgreSQL environment | No concurrent operation can leave org ownerless; actor authorization and audit writes commit atomically. | Race/deactivation/handoff tests against disposable PG. | Large |
| BC-P1-04 | P1 | Define user profile and account lifecycle, including password reset, email verification, deactivation and recovery. | Auth service/API, models/migrations, frontend | Auth provider/SMTP decision | User can verify, recover, edit permitted profile fields, and deactivate safely; Owner invariant retained. | API, security and lifecycle tests. | Medium/Large |
| BC-P1-05 | P1 | Validate GST/tax document scope with a qualified domain reviewer; explicitly define compliance limits. | Tax service, DTOs, templates, docs | Jurisdiction/product requirements | Supported tax scenarios and required invoice fields are documented and reviewed; unsupported e-invoice/IRN claims are absent. | Golden financial cases and domain review. | Medium |
| BC-P1-06 | P1 | Verify PDF, file upload, private storage, MIME and attachment workflows in staging. | PDF renderer, files API, storage driver, bucket config | Staging storage and browser | Organization-isolation, size/type, lifecycle and download cases pass with private bucket. | Staging synthetic-file tests; no customer documents. | Medium |
| BC-P1-07 | P1 | Choose browser token/session protection and CSP enforcement plan. | `src/stores/useAuthStore.js`, `src/services/api.js`, Nginx | Auth architecture choice | Documented XSS/session threat model; CSP validated; token exposure minimized. | Browser security review and CSP report-only telemetry before enforcement. | Medium |
| BC-P2-01 | P2 | Finish nested/repeating/conditional form UX and designer parity. | `DynamicFormRenderer.jsx`, builder, schema engine, preview | BC-P1-02 | Builder, runtime renderer, snapshot and PDF share equivalent behavior for supported controls. | Component/unit tests and browser workflows. | Large |
| BC-P2-02 | P2 | Add provider-backed customer delivery and delivery history/retry. | Document/share service, settings, UI, new provider integration | Provider and consent requirements | Email/WhatsApp workflow records delivered/failed state and does not claim successful delivery before provider confirmation. | Mock provider tests, then sandbox-provider acceptance. | Large |
| BC-P2-03 | P2 | Optimize report/history queries and export resource limits. | Report/export services, indexes, request config | Representative data | Bounded queries/exports with correct date/timezone and tenant filtering. | Synthetic large dataset performance checks. | Medium |
| BC-P3-01 | P3 | Decide whether to revive or archive Tauri desktop shell and audit unused packages/legacy preview code. | `desktop/`, root `server/`, package manifests/docs | Runtime-path decision | Release scope and supported runtime paths are explicit; unused dependencies removed only with tests. | Clean build and dependency audit. | Medium |

## 13. Recommended development sequence

1. Preserve the workspace and make an isolated backup/branch/worktree before feature work. This audit found no Git metadata in the provided workspace.
2. Decide whether the Express/SQLite preview remains supported. Establish a single documented local command for the chosen FastAPI/PostgreSQL path; prevent dev/prod parity confusion.
3. Close the database identity/RLS boundary before public production traffic. The Supabase Auth/PostgREST prototype is a candidate, not an integrated fix. Complete its real crypto test prerequisites and independent disposable-project review before porting flows.
4. Replace shared-password invitation creation with verified, expiring invitation acceptance. Add email verification/password recovery and account lifecycle rules.
5. Review migration 0008 on a dedicated disposable PostgreSQL instance, including concurrent Owner handoff and deactivation. Verify migration function owners and privileges. Do not infer live application status from the local file.
6. Make the frontend install/build reproducible and run all non-destructive/unit checks in CI. Add explicit database URL guards so integration tests cannot target production.
7. Run browser/API E2E workflows against disposable PostgreSQL and Storage; exercise invoices, quotation public access, payment/reversal, reports, exports and files.
8. Stage deployment with explicit release-time migration job, verified least-privilege runtime role, network restrictions, private Storage, TLS, proxy trust, backups and recovery exercise.
9. Only then open a controlled initial release. Track legal/tax scope and post-MVP improvements separately.

Minimum safe initial-release controls: one authoritative backend; validated least-privilege runtime role; tenant identity that cannot be selected by an untrusted database caller; tested RLS and Owner invariants; no shared invitation credential; private verified storage; request and proxy controls; backup/restore and migration procedures; and repeatable clean-checkout builds plus disposable-database E2E tests.

## 14. Unknowns requiring manual verification

1. Which Supabase project is currently active, its PostgreSQL version, and whether migrations through 0008 are applied.
2. Current `billcraft_app` role attributes/memberships/object ownership, RLS/FORCE RLS coverage, policies, grants and `alembic_version` access.
3. Current Supabase Data API exposed schemas/roles, Storage bucket privacy/size/MIME policy and Storage RLS policies.
4. Whether the migration has been applied after the previously reviewed version; no current live catalog inspection occurred.
5. Whether GoDaddy/cPanel or another host is active, and which reverse proxy/CDN/TLS/access-log/real-IP configuration is deployed. Repository Nginx config is only an example.
6. Production secrets and URL variables, intentionally not inspected.
7. Whether local `backend/.venv` matches an intended release lock/build image; exact package metadata was inspected locally, but no clean install was performed.
8. Browser rendering/accessibility/performance, actual Chromium support, production PDF fonts, and CSP violations.
9. Real customer delivery/provider credentials, retention/legal requirements, invoice legal compliance, and payment reconciliation requirements.
10. Current branch/commit/worktree state; the workspace is not a Git checkout.

## 15. Audit completion statement

Only `BILLCRAFT_FULL_PROJECT_AUDIT.md` was created by this task. Application source, existing documentation, migrations, environment files, databases, Supabase, and deployment infrastructure were not modified. No secrets or `.env` values were accessed or printed. Full application integrations remain explicitly unverified.
