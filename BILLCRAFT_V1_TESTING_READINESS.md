# BillCraft V1 Controlled Testing Readiness

**Scope:** Source-level review for a limited group of external testers. This review did not connect to Supabase or any database, inspect environment-file values, or change application, database, migration, or deployment settings.

## 1. Current Application Status

BillCraft has a substantial React frontend and a FastAPI backend with authentication, organization membership, billing, quotation, reporting, document, and file workflows. The FastAPI path uses Argon2 password hashing, signed access and refresh tokens, organization membership checks, transaction-local RLS context, an application-role startup guard, organization-scoped file records, and bounded request-body handling. These protections are present in source; live deployment and database state were not verified.

The root development command still starts the Express/SQLite preview (`package.json:6-8`, `server.ts:10-20`), while the production deployment documentation identifies FastAPI as authoritative. The active external tester endpoint is unknown. That distinction matters because the preview has a separate authentication and demo-data path.

## 2. Confirmed Release Blockers

### RT-01 — Newly invited accounts receive a shared default password

- **Affected files:** `backend/app/schemas/dto.py:32-36`; `backend/app/services/org_service.py:308-334`; `src/modules/settings/UsersPage.jsx:106-127`.
- **Evidence:** `MemberInviteRequest` supplies a shared default when no password is provided. The member-management form submits email, name, and role without a password. `invite_member()` creates a user for an unknown email and hashes the request password. Thus the ordinary UI path provisions a new account with a credential shared by all such invitations. The branch does not reset the password for an already-existing account.
- **Realistic impact:** Anyone who learns the shared credential and an invited user's email can sign in as that newly created user and access the user's organization permissions, including private business records. This is an account impersonation path, not just a password-policy concern.
- **Minimum change:** Remove shared-default account creation. For controlled testing, allow managers to add only already-registered users; have invitees register and establish their own password first. Return a non-sensitive response for an unknown email. A later invitation-token flow can restore account provisioning.
- **Verification:** Add service/API tests proving an unknown email is not turned into an account, no shared credential is accepted or created, and an existing registered user can be added without changing their password. Verify the invited user must authenticate with their own chosen password before accessing the organization.
- **Release condition:** This blocks controlled testing while the current add-member flow can create new accounts. Disable that account-creation path or make the described minimum change before testers use member invitations.

## 3. Unverified Risks

### UR-01 — External endpoint may serve the Express/SQLite preview

- **Source evidence:** `package.json:6-8` starts `server.ts`; `server.ts:10-20` initializes SQLite and mounts Express routes before the frontend. The runtime architecture review documents that the frontend defaults to `/api/v1`, and that the Express API lacks several routes present in FastAPI. The production deployment documentation describes FastAPI as authoritative.
- **Why unverified:** No active hosting endpoint or deployment process was inspected. Source alone cannot establish which server external testers will reach.
- **Risk if confirmed:** The preview uses a separate auth/database path and seeded demo data. If internet-accessible with demo accounts, a tester could access shared demo accounts or data, and the frontend may exercise a different API contract than the intended FastAPI application.
- **Required check before release:** Verify through the hosting configuration and a non-sensitive health/API response that the tester URL routes to FastAPI and its intended PostgreSQL environment. Do not expose the preview or demo accounts to external testers.

### UR-02 — Database RLS identity is based on caller-settable transaction settings

- **Source evidence:** `backend/app/core/rls.py:28-35` sets transaction-local custom settings; migration `backend/migrations/versions/0007_phase10_billcraft_app_rls.py:172-201` reads those settings in RLS helper functions. Migration 0008 also contains trigger protections built on the application context. The runtime role guard in `backend/app/core/database.py:85-121` limits role attributes but does not make custom settings cryptographically authenticated.
- **Why not classified as a confirmed external-user vulnerability:** The normal FastAPI dependency validates the application JWT and organization membership before setting the RLS context (`backend/app/core/deps.py:25-45, 55-98`). This review found no demonstrated HTTP route that lets a tester set arbitrary PostgreSQL settings or submit arbitrary SQL. The weakness becomes exploitable if a caller obtains the runtime database credential, gains SQL execution, or an injection/bypass path is found; none was established here.
- **Required check before release:** Keep runtime database credentials exclusively server-side, restrict database connectivity to the application deployment where the host supports it, and verify no externally reachable SQL or SQL-injection path exists. Treat credential exposure or confirmed arbitrary SQL execution as a release blocker because it could permit cross-tenant context forgery.

### UR-03 — Access logs may retain public quotation share tokens

- **Source evidence:** FastAPI request logging uses a matched route template rather than the request-supplied path (`backend/app/main.py:184-190`), which protects its application logs. `deployment/nginx.conf.example` does not establish the actual active ingress or its inherited access-log format.
- **Why unverified:** The Nginx example is not proof of active hosting configuration, and no CDN, proxy, or host-panel logging settings were inspected. Default proxy access logs can include the request target; public quotation tokens are in URL paths.
- **Required check before release:** Confirm the active reverse proxy/CDN/access logs omit or redact public quotation token paths, and restrict log access. If token-bearing paths are present in accessible logs, treat it as a blocker and disable or sanitize those logs.

### UR-04 — Live database and Storage controls are not verified in this readiness review

- **Source evidence:** Application source includes a startup role guard (`backend/app/core/database.py:85-121`), tenant RLS context setup, and organization-scoped file authorization (`backend/app/api/v1/files.py:124-173`).
- **Why unverified:** No database connection was made. Current live migration state, RLS enablement/policies, role grants, bucket privacy, and deployed object-storage configuration cannot be inferred safely from source files.
- **Required check before release:** Confirm the existing approved deployment records show the expected restricted runtime role, RLS policies, private document bucket, and correct storage configuration. Do not grant testers database or service-role credentials.

## 4. Deferred Improvements

- Email verification and anti-abuse controls for public self-registration. This review found no evidence that a tester can use registration to impersonate an existing account; spam and false-email prevention can be handled separately for a small controlled cohort.
- A full invitation-token and password-setup lifecycle. The immediate release-safe option is registered-users-only membership; a secure invitation flow can follow.
- Replacing custom JWT authentication or redesigning database access. No HTTP-reachable exploit requiring an architecture replacement was demonstrated in this focused review.
- Additional CSP, observability, and defense-in-depth work that does not currently establish a tester-reachable path to another tenant's data or unauthorized business changes.

## 5. Final Release Decision

**Ready after specific critical fixes.** The shared-default invitation credential is a confirmed, reachable account impersonation path and should be removed or made unavailable before testers use member management. Before opening access, also verify that the active URL serves FastAPI rather than the preview and that deployed database, Storage, and ingress controls match the intended configuration; those are deployment verification items, not confirmed source vulnerabilities in this review.

## 6. Fixed Scope

1. Stop creating accounts from member invitations with the shared default credential; permit adding an existing registered user for the controlled test cohort.
2. Verify the external tester endpoint is the intended FastAPI deployment and does not expose the Express/SQLite demo path.
3. Verify the deployed runtime role/RLS, private document Storage configuration, and ingress log handling for quotation-token paths.

**Review boundary:** No application fixes were made. No database, Supabase, migration, environment, or deployment settings were accessed or changed.
