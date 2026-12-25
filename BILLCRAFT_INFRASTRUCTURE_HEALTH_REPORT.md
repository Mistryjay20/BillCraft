# BillCraft Infrastructure Health Report

Investigation date: 2026-12-24  
Scope: local source/configuration inspection plus guarded read-only connectivity probes. No code, environment, database, migration, or Storage object was changed.

## 1. Runtime Environment

### Verified local facts

- Backend interpreter: `backend/.venv/Scripts/python.exe`, Python **3.12.7**.
- The venv was created from `E:\Anaconda2\python.exe`; `backend/.venv/pyvenv.cfg` records `home = E:\Anaconda2` and `include-system-site-packages = false`.
- `asyncio` therefore comes from the base interpreter at `E:\Anaconda2\Lib\asyncio`. This is normal venv behavior for the standard library. The installed third-party packages resolve from `backend/.venv/Lib/site-packages`; there is no evidence that global Anaconda site-packages are being added.
- Installed packages include Playwright **1.49.1**, FastAPI **0.115.6**, SQLAlchemy **2.0.36**, Alembic **1.14.0**, and psycopg **3.2.3**.
- Playwright's local browser cache contains Chromium revision `chromium-1148`, including `chrome.exe`; the package and cached browser revision are present.
- The local probe's event loop was `asyncio.windows_events.ProactorEventLoop`. A subprocess probe was blocked with `PermissionError` when Windows pipe creation was denied in this investigation environment. This is an environment restriction, not a reproduced application failure.
- The reported user-terminal `NotImplementedError` was not available as a local log file and could not be reproduced here. On Windows, `NotImplementedError` from asyncio subprocess creation is consistent with a `SelectorEventLoop`, which does not implement subprocess transports. The Anaconda standard-library path by itself does **not** prove that Anaconda caused that error.
- The backend renderer starts Playwright's driver and Chromium through subprocesses (`backend/app/pdf/playwright_renderer.py:52-54`). No application event-loop policy override was found in the backend/deployment source search.

### PDF rendering diagnosis

The known terminal evidence places the failure in `asyncio.create_subprocess_exec`, before Chromium rendering begins. The project has the Playwright package and a Chromium cache, so a missing browser install is not supported by this local evidence. The exact running event-loop class from the user's failing server is unavailable; therefore the event-loop cause is strongly indicated by the reported `NotImplementedError`, but not independently verified.

**Primary category:** Python/runtime environment issue.  
**Status:** The subprocess boundary is confirmed; the exact failing loop/runtime configuration is unverified.

## 2. Database Compatibility

### Connection and revision checks

- FastAPI's SQLAlchemy engine selects `DATABASE_URL` (`backend/app/core/database.py:12-32, 80-81`). Alembic selects `settings.effective_migration_database_url`, which prefers `DIRECT_DATABASE_URL` (`backend/migrations/env.py:11-17, 41-46`; `backend/app/core/config.py:142-145`).
- I checked that both configured targets matched the previously identified BillCraft Supabase project before attempting any connection. Both read-only connection attempts failed during pooler routing with the sanitized category **tenant/user not found** (`ENOTFOUND`). The database query phase was never reached. No URL, password, or key was printed.
- Consequently, the **current live Alembic revision, live table/column state, and SQLSTATE/message for the reported endpoint failures could not be verified**. The prior reported revision `0007_phase10_billcraft_app_rls` is treated below as user-provided prior evidence, not a fresh live query result.
- The only runtime exceptions supplied for the failing endpoints were SQLAlchemy `ProgrammingError` classifications. No raw traceback, PostgreSQL SQLSTATE, or server detail was present in repository logs; no runtime log files were found in the workspace.

### Migration chain and required schema

The checked-in chain is linear. The current source head is `0010_pending_organization_invitations`:

`0007_phase10_billcraft_app_rls` → `0008_owner_role_authorization` → `0009_custom_document_number_patterns` → `0010_pending_organization_invitations`

- `0008_owner_role_authorization.py` depends on 0007. It adds Owner-role authorization protection (trigger/function and constraints); it does not add the missing settings fields or invitations table.
- `0009_custom_document_number_patterns.py` (`backend/migrations/versions/0009_custom_document_number_patterns.py:11-45`) adds four columns to `public.organization_settings`: `invoice_suffix`, `invoice_number_pattern`, `quotation_suffix`, and `quotation_number_pattern`.
- `0010_pending_organization_invitations.py` (`backend/migrations/versions/0010_pending_organization_invitations.py:12-59`) creates `public.organization_invitations`, its indexes, role check, RLS, policy, and application-role grants. It is a required dependency for the pending-invitation workflow.

### Failing endpoint analysis

| Reported endpoint | Source dependency | Likely cause if live revision is still 0007 | Confidence |
|---|---|---|---|
| `GET /organizations/{org_id}/settings` | `get_org_settings()` loads the mapped `OrganizationSetting` (`backend/app/services/org_service.py:605-637`; model `entities.py:136-148`). | SQLAlchemy selects all mapped columns, including 0009's four fields. Missing columns would produce PostgreSQL `UndefinedColumn`, wrapped as SQLAlchemy `ProgrammingError`. | Strong, conditional on revision 0007 still being live. |
| `GET /tax/config` | `get_tax_configuration()` loads `OrganizationSetting` (`backend/app/services/billing_service.py:308-335`). | Same missing 0009 columns can make the ORM query fail before tax configuration is returned. | Strong, conditional on revision 0007 still being live. |
| `GET /organizations/{org_id}/invitations` | `list_pending_invitations()` queries `OrganizationInvitation` (`backend/app/api/v1/orgs.py:66-73`; repository in `backend/app/repositories/org_repo.py:86-105`). | Missing 0010 table would produce PostgreSQL `UndefinedTable`, wrapped as SQLAlchemy `ProgrammingError`. | Strong, conditional on revision 0007 still being live. |
| `POST /organizations/{org_id}/members` | `invite_member()` uses `OrganizationInvitation` for pending invitations (`backend/app/api/v1/orgs.py:49-60`; service `org_service.py:322-427`). | The unknown-email/pending-invitation path requires the 0010 table. A direct add for an already registered user may use a different path, so the precise failed branch is not known. | Strong for pending invite branch; branch from supplied log is unverified. |

The evidence does not include the actual PostgreSQL messages, so `UndefinedColumn` and `UndefinedTable` are expected consequences of revision 0007, not observed exception details. Application source and migration 0010 define `organization_invitations`; the mapped settings model contains the four 0009 fields.

**Primary category for the four endpoint failures:** Database schema/migration issue, **conditional on the previously reported live revision 0007 remaining current**. The present inability to connect is a separate Supabase pooler configuration/availability blocker.

## 3. Supabase Storage

### Configuration and endpoint construction

- Runtime configuration selects `STORAGE_DRIVER=supabase` and bucket name `billcraft-documents`; the non-empty server-side Storage configuration passed validation. Configuration values were not printed.
- The currently loaded `SUPABASE_URL` has a non-root path containing `/rest/v1`. The checked-in `backend/.env.example:36` has the same path shape, while `docs/ENVIRONMENT_CONFIGURATION.md:23` and `docs/PRODUCTION_DEPLOYMENT.md:77` describe the project root URL.
- `SupabaseStorageDriver` appends `/storage/v1/object/{bucket}/{key}` directly to the configured base URL (`backend/app/storage/driver.py:171-174`). Thus a base URL containing `/rest/v1` produces the malformed `/rest/v1/storage/v1/object/...` route shown in the supplied log. The configured path and supplied 404 path agree.
- The correct object endpoint is rooted at `/storage/v1/object/...`; `/rest/v1` is the PostgREST API prefix and must not be part of the Storage base URL.
- The upload request uses the service-role credential in server-side auth headers (`driver.py:162-169, 214-230`). The code's requested object path is `attachments/{organization_id}/{file_id}/{sanitized_filename}` (`backend/app/api/v1/files.py:119-135`) for both attachments and organization logos. This is organization-scoped at the application path level.

### Bucket, permissions, and size

- A read-only bucket health GET was attempted against the configured project and bucket. The network operation failed before an HTTP response, so bucket existence, private status, live file-size limit, MIME restrictions, and actual service-key validity remain unverified.
- The supplied log's HTTP 404 has a code-supported likely cause: the malformed `/rest/v1/storage/v1/...` path, consistent with the current configuration. It is not possible to prove from the log alone that this is the only cause; a missing bucket or wrong project could also return 404.
- Application upload limits are 5 MiB for attachments and 20 MiB for organization logos (`backend/app/api/v1/files.py:24-26, 197-210`; `backend/app/core/config.py:107-108`). The request-size middleware gives the logo route an upload allowance including multipart overhead (`backend/app/main.py:95-107, 232-233`).
- The earlier reported Storage bucket limit was 10 MiB. If that remains the deployed limit, uploads above 10 MiB will fail even after correcting the URL. This limit was not re-queried.
- Nginx example configuration is not evidence of the actual ingress limit. A deployed proxy and the bucket both need limits at least as large as the intended logo size plus HTTP multipart overhead.

**Primary category:** Supabase configuration issue.  
**Root cause evidence:** malformed base URL path is confirmed locally and matches the logged request path.  
**Live bucket/permission status:** unconfirmed.

## 4. Backend and Frontend Integration

- The frontend defaults to `/api/v1` (`src/config/runtime.js:1-3`). Vite only proxies `/api` when `VITE_API_PROXY_TARGET` is set (`vite.config.ts:16-28`). The documented FastAPI development target is `http://127.0.0.1:8000` (`BILLCRAFT_LOCAL_SETUP_GUIDE.md`).
- The root `package.json` `dev` and `start` scripts launch `server.ts`, the legacy Express/SQLite preview; they do not start FastAPI. `build` and `preview` use Vite. For the approved architecture, run FastAPI separately and set Vite's proxy target to its local origin.
- No local listener was found on the usual Vite/API ports (3000, 5173, 8000, 8080) during this check. Therefore, which server handled the user's failing requests cannot be independently verified from this workstation.
- The reported SQLAlchemy `ProgrammingError` entries indicate those requests reached a FastAPI/SQLAlchemy path, but the logs do not establish the serving process or exact frontend proxy configuration.
- No source-level API base mismatch was found for the intended Vite + FastAPI setup. A configuration mismatch remains possible if the root legacy `npm run dev` preview was used or if `VITE_API_PROXY_TARGET` points elsewhere.

## 5. Overall Findings

| Finding | Primary category | State |
|---|---|---|
| PDF renderer subprocess failure | Python/runtime environment issue | Subprocess failure confirmed by supplied traceback; exact event-loop configuration not verified. |
| Settings and tax-config 500s | Database schema/migration issue | Strong conditional cause: if live revision remains 0007, ORM reads include 0009 columns absent from that revision. Exact PostgreSQL errors not available. |
| Invitation API 500s | Database schema/migration issue | Strong conditional cause: pending invitation routes need the table introduced by 0010; exact failed branch/error not available. |
| Storage upload 404 | Supabase configuration issue | Malformed `SUPABASE_URL` path is confirmed and matches the supplied request path. Bucket state remains unverified. |
| Supabase connection probes fail | Unconfirmed — more evidence required | Both runtime and migration pooler connections return a tenant/user lookup failure before SQL; exact project-side cause cannot be determined locally. |
| 20 MiB logo limit vs earlier 10 MiB bucket limit | Supabase configuration issue | Earlier bucket limit was 10 MiB; current limit was not rechecked. |
| Which local server serves requests | Unconfirmed — more evidence required | No common local ports were listening; source supports both legacy Express preview and Vite/FastAPI workflows. |

## 6. Recommended Fix Sequence

1. **Correct the Storage base URL configuration.** Set `SUPABASE_URL` to the Supabase project root origin, with no `/rest/v1` suffix. Files/settings: the deployment environment and the incorrect example at `backend/.env.example:36` (documentation/example correction only after approval). No database migration. Verify using the driver's read-only bucket health GET, then a controlled upload only after separate approval. Preserve the private bucket and service-role handling.
2. **Restore a verifiable database connection.** In the Supabase dashboard, confirm the project's current pooler host/region and exact username format, then update the appropriate deployment setting outside this investigation. Both configured targets currently fail before PostgreSQL authentication/query. Do not apply migrations until the intended target and backup are confirmed.
3. **Verify live Alembic revision and schema with read-only SELECTs.** If the revision is still 0007, review 0008's Owner-role triggers/protections and apply only the sequential forward chain 0008 → 0009 → 0010 after the usual backup and approval. 0009 is required for settings/tax model columns; 0010 is required for pending invitations. Do not skip 0008 because 0009 depends on it. Verify the revision and schema after application. Migration needed: yes, conditionally.
4. **Fix the Windows subprocess runtime.** Reproduce from the same command/environment used by the failing FastAPI worker and log only the event-loop class. Ensure subprocess-capable Proactor behavior on Windows. Since this venv was built from Anaconda, the cleanest environment correction—if the user's running loop is Selector or Anaconda policy is implicated—is to recreate the venv from a supported standard CPython 3.12 installation and install the existing requirements without changing versions. Confirm `asyncio.create_subprocess_exec` works in that same server environment, then render a synthetic PDF. No database migration.
5. **Confirm file-size limits end-to-end.** After Storage URL correction, verify the bucket's configured limit with a read-only GET and ask the hosting provider/admin to verify actual ingress `client_max_body_size`. If the bucket remains 10 MiB, raise its configured limit only through an approved Storage configuration change; no schema migration. Do not test by uploading customer data.
6. **Use the intended frontend/backend startup path.** Start the documented FastAPI app and Vite separately with `VITE_API_PROXY_TARGET` set to the local FastAPI origin. Avoid root `npm run dev` when validating the PostgreSQL-backed application because it starts the Express/SQLite preview. No migration.

Potential impact: applying migrations 0008-0010 changes Owner authorization protections, adds numbering settings columns, and enables pending invitations. Review 0008 and take a recoverable backup first. Correcting only the Storage URL changes the API base path used for Storage calls; it does not affect PostgREST calls, which have their own `/rest/v1` route construction.

## 7. Final Health Summary

### Working or present

- FastAPI and SQLAlchemy source paths exist, as do all migration files through source head 0010.
- The local backend venv, Playwright package, Chromium cache, and Vite frontend are present.
- The frontend API base defaults to `/api/v1`, and Vite has an optional proxy to FastAPI.

### Failing

- The supplied PDF export fails at subprocess creation before Chromium rendering.
- The supplied settings, tax, and invitation API calls return 500 with SQLAlchemy `ProgrammingError` classifications.
- The supplied Storage upload returns 404 at a malformed path that is reproduced by current `SUPABASE_URL` path configuration.
- Current local read-only Supabase DB probes cannot establish a database session; the pooler reports target tenant/user lookup failure.

### Unverified

- Current live Alembic revision and exact database columns/tables.
- Exact PostgreSQL SQLSTATE/details for the four reported API failures.
- Storage bucket existence, object permissions, service credential validity, MIME policy, and present size cap.
- Whether the user's runtime event loop was a Windows Selector loop or another process restriction.
- Which frontend/backend process served the observed requests and what the active hosting proxy allows.

### Priority and architecture decision

First correct the malformed Storage URL and verify the connection settings/targets without exposing credentials. Then obtain a successful read-only database connection and verify the migration revision before considering the reviewed sequential migrations. Diagnose the actual FastAPI worker's Windows event loop separately; the current Anaconda path alone is not the cause. The existing React + FastAPI + PostgreSQL + Supabase Storage architecture remains suitable to retain; the evidence points to configuration/runtime and schema-alignment problems, not a need to replace the architecture.

### Safety record

- No source files or environment files were modified.
- No migration was created, applied, or changed.
- Database probes executed only `SELECT` statements; both failed before SQL could execute.
- Storage probe was a read-only bucket health GET; it failed before receiving an HTTP response.
- No Storage object was uploaded, downloaded, modified, or deleted.
- No application server was started.
