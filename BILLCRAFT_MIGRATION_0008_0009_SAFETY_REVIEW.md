# BillCraft Migrations 0008 and 0009 — Safety Review

**Scope:** Local source review only. No database connection, SQL execution, migration, or record change was performed. The current live revision `0007_phase10_billcraft_app_rls` is treated as the user-provided fact; it was not independently checked during this review.

## 1. Executive summary

Migration 0008 adds a role-value constraint and two `SECURITY DEFINER` trigger functions. The triggers enforce the Owner/Admin hierarchy and prevent membership operations or account deactivation from removing the last active Owner. It does not modify RLS policies, table grants, or stored records.

The central security concern is that 0008 uses `app_security.current_user_id()`, `current_org_id()`, and `context_mode()` from migration 0007 as trusted authorization identity. In 0007 those values are read from PostgreSQL custom settings. A session using `billcraft_app` can set those settings itself. Consequently, 0008's trigger checks can be satisfied with a forged Owner identity and organization context. The trigger logic is a useful invariant guard, but it does not establish a trustworthy actor identity or repair the existing tenant-context trust boundary.

Migration 0009 adds four organization-settings columns. It preserves current document numbers and does not populate or rewrite document rows. Its Alembic parent is 0008, so starting at 0007 and upgrading to 0009 runs both migrations in order.

**Recommendation: NO-GO for applying 0008/0009 to the live project now.** First resolve the forged-context authorization boundary, rehearse both migrations on a disposable clone, check existing data, and verify a restorable backup. The repository documentation says live Supabase backup verification is pending. Current plan, backup point, and restore status cannot be established from this local review.

## 2. Migration 0008: exact changes

Source: `backend/migrations/versions/0008_owner_role_authorization.py`.

### 2.1 Revision and dependency

- Revision: `0008_owner_role_authorization` (line 11).
- Parent: `0007_phase10_billcraft_app_rls` (line 12).
- No branch labels or additional dependencies.

### 2.2 Role check constraint

At lines 18–23, `upgrade()` adds `ck_organization_users_role` to `public.organization_users`. Accepted values are exactly `Owner`, `Admin`, `Staff`, and `Viewer`.

The ORM model already declares a same-named role check, but migration `0001_initial_schema.py` does not create that constraint. Thus the forward migration appears to close a model-versus-migration gap for databases built from the committed migration chain. Before applying it, inspect the live constraint catalog and distinct role values: the add-constraint operation can fail if an unexpected existing role value is present or if the constraint already exists from a manual change. The source has no pre-check or `IF NOT EXISTS` guard.

### 2.3 Organization-membership trigger function

At lines 26–153, the migration creates/replaces `app_security.enforce_org_membership_owner()` as a `SECURITY DEFINER` PL/pgSQL trigger function with `search_path = pg_catalog`. Table and helper references are schema-qualified.

For INSERT, UPDATE, and DELETE, the function:

1. Derives the affected organization from `NEW` or `OLD` and reads the actor from `app_security.current_user_id()` (lines 45–52).
2. Requires non-null actor/organization context, matching current organization, and context mode `tenant` or `auth` (lines 49–52).
3. Locks the organization row `FOR UPDATE` (lines 55–58).
4. Rejects changing a membership's organization or user identity on UPDATE (lines 60–65).
5. On INSERT, counts active Owners and all membership rows, verifies the target user is active, and permits bootstrap only when the organization has no membership rows and the new Owner is the current actor (lines 67–88).
6. Otherwise requires an active Owner or Admin actor. Admin cannot assign Owner (lines 90–103).
7. On UPDATE/DELETE, requires an active Owner or Admin actor. An Admin cannot modify or remove a row whose old role is Owner; only an Owner can grant Owner (lines 106–124).
8. Computes the projected number of active Owners and rejects an operation if it would be below one (lines 126–149).

The guard is attached to `public.organization_users` for each row before INSERT, UPDATE, or DELETE at lines 155–157. This protects direct membership mutations as well as service-layer operations, subject to the identity-context weakness described in section 5.

The two FastAPI bootstrap paths match the trigger's intended shape: `register_user()` creates the user and organization before inserting the first Owner (`backend/app/services/auth_service.py`, lines 60–108), while `create_organization()` inserts a new organization and then its Owner (`backend/app/services/org_service.py`, lines 232–281). The trigger does not distinguish these application paths from another session that supplies the same GUC values; it only checks that the organization is empty and the claimed actor is the inserted Owner.

### 2.4 Membership function permissions and ownership

At lines 159–160, the migration revokes all privileges on this function from `PUBLIC` and `billcraft_app`. The function is intended to be called through its trigger, not directly. There is no explicit `ALTER FUNCTION ... OWNER TO ...`, and no explicit `GRANT EXECUTE`. A newly created function is owned by the role that runs the migration; `CREATE OR REPLACE` retains the existing owner if one already exists. The database owner cannot be confirmed from source alone.

The fixed `pg_catalog` search path and schema-qualified object references reduce name-shadowing risk. If the function owner is `postgres`, it is a superuser/security-definer execution context and bypasses ordinary RLS. That is not demonstrated by local source inspection; it depends on the actual Alembic connection role and resulting catalog ownership. Ownership and grants should be explicitly checked in a disposable rehearsal and in the target before any production change.

### 2.5 User-deactivation trigger function

At lines 163–215, the migration creates/replaces `app_security.prevent_last_owner_deactivation()` as another `SECURITY DEFINER` function with fixed `search_path = pg_catalog`.

It runs only on an UPDATE of `users.is_active` that changes a user from active to inactive (lines 188–190). It requires an actor and organization context and requires the actor to have an active Owner or Admin membership in the context organization (lines 176–190). It then finds every organization where the target user is an Owner, sorts those organization IDs, locks each organization row in that order, counts active Owners, and rejects deactivation if any affected organization would have no remaining active Owner (lines 193–210).

The trigger is attached to `public.users` for updates of `is_active` at lines 217–219. It does not add a deactivation API or deactivate any existing user. Code search found no current FastAPI user-deactivation endpoint or service operation. The guard therefore protects direct/future deactivation updates, but no application workflow currently exercises it.

Authorization is checked against the single `context_org` only; the function does not independently require that this actor is authorized in every organization affected by the target user's deactivation. That matters if a future endpoint allows one organization manager to deactivate a global user account. Such an endpoint must define and enforce cross-organization authority at the service layer. The raw-GUC weakness also makes the current check forgeable.

### 2.6 Effects on policies, grants, records, and roles

Migration 0008:

- Does **not** create, alter, or drop RLS policies.
- Does **not** change table, schema, sequence, or role grants.
- Does **not** create or alter database roles.
- Does **not** backfill, promote, demote, or deactivate records.
- Adds one check constraint and two row triggers, backed by two trigger functions.
- Revokes direct function execution from `PUBLIC` and `billcraft_app` for those trigger functions.

The security behavior remains dependent on migration 0007's existing RLS policies and raw custom-setting helpers.

## 3. Migration 0009: exact changes

Source: `backend/migrations/versions/0009_custom_document_number_patterns.py`.

- Revision `0009_custom_document_number_patterns`; parent `0008_owner_role_authorization` (lines 11–12).
- Adds to `public.organization_settings`:
  - `invoice_suffix VARCHAR(32) NOT NULL DEFAULT ''`.
  - `invoice_number_pattern VARCHAR(128) NULL`.
  - `quotation_suffix VARCHAR(32) NOT NULL DEFAULT ''`.
  - `quotation_number_pattern VARCHAR(128) NULL`.
- It does not alter invoices, quotations, sequence rows, RLS, grants, or roles.
- Existing rows receive the empty suffix defaults and NULL patterns. No existing invoice or quotation number is regenerated.
- Downgrade drops those four settings columns (lines 40–45). It does not change document numbers or sequence rows, but it permanently discards the configured suffixes and patterns.

## 4. Risks to current data and tenant isolation

### Confirmed from migration source

1. **Forged identity and organization context — Critical.** 0008 trusts helper functions backed by caller-set custom GUCs. In 0007, `current_org_id()`, `current_user_id()`, and `context_mode()` read `current_setting('app.current_org_id'/'app.current_user_id'/'app.context_mode', true)` (0007 lines 172–220). A `billcraft_app` session can set these values. The 0007 RLS policies scope `organization_users` by `current_org_id()` and permit membership resolution through these helpers (0007 lines 334–360). A compromised runtime database credential can therefore forge an Owner identity/context and satisfy 0008's trigger checks. This undermines Owner-role protection and tenant isolation; 0008 does not fix it.
2. **Bootstrap uses the same forgeable identity — High.** The first-Owner exception requires an empty organization and `NEW.user_id = actor_id` (0008 lines 84–88), but `actor_id` comes from the forgeable helper. The logical empty-org restriction is useful for ordinary application calls but is not a cryptographic or role-based bootstrap boundary.
3. **No database-enforced audit event — High.** The trigger authorizes/rejects membership mutations but does not write `audit_logs`. Current FastAPI member operations write audit records in the same transaction (`org_service.py` lines 318–374 and 376–417). A caller that mutates directly through SQL can skip those service writes; the GUC gap makes this a realistic concern for the runtime DB credential.
4. **Ownerless organizations are not repaired — Medium.** No data migration promotes users. If an organization already has memberships but zero active Owners, Admin cannot promote them under this guard. Such an organization remains without an Owner and needs a separately authorized recovery path.
5. **Deactivation path is not present in current FastAPI code — Informational/Medium operational concern.** The trigger does not prove that future deactivation calls are authorized across every affected organization. No current API/service deactivation operation was found by repository search.
6. **Constraint preflight is required — Medium.** The check constraint is added as a validated constraint, not `NOT VALID`. Existing role strings outside the four allowed values cause upgrade failure. Existing data is not changed to fix such values.
7. **Function owner is implicit — Medium.** The migration doesn't explicitly set the trigger functions' owner. The executor role determines ownership, or an existing owner persists under `CREATE OR REPLACE`. A privileged owner can bypass RLS while executing the function. Source code alone cannot confirm actual owner/role attributes.
8. **Locking can block writes during upgrade — Low/Medium operational.** The validated check constraint and trigger installation take PostgreSQL table locks; constraint validation scans existing membership rows. Table size and active traffic are unknown, so duration and blocking cannot be estimated here.

### Data-specific items not verifiable without a read-only live preflight

- Whether all current role values satisfy the new constraint.
- Whether any organization already has no active Owner.
- Whether any active user is Owner in multiple organizations.
- Whether same-named functions, triggers, or constraints were manually created.
- Actual function owner, EXECUTE grants, RLS state, and role attributes.
- Current table sizes, write volume, and expected lock duration.
- Whether migration 0008 or 0009 was partially applied outside Alembic.

No current customer, invoice, quotation, or user rows are changed by the migration source. They can still be affected by trigger behavior on subsequent membership or deactivation writes, and the migration can fail on incompatible pre-existing role values.

## 5. Safest backup and recovery readiness procedure

### Current repository evidence

`docs/DATABASE_BACKUP_RESTORE.md` describes daily managed backups and optional PITR, plus a logical `pg_dump` path. The same document says live Supabase cloud backup/restore verification is pending. The local `scripts/backup_postgres.sh` requires `pg_dump`. In the previous local check, `pg_dump` was not installed, and there was no evidence of a recoverable Supabase backup for this project. This review did not access the Supabase Dashboard or database.

### Recommended before any live migration

1. In the Supabase Dashboard, verify the exact project, plan, backup/PITR mode, most recent recoverable point, and retention window. A managed backup being enabled is not sufficient; record its timestamp and confirm it precedes the migration window.
2. Create a pre-migration logical backup with Supabase CLI `db dump` or a compatible `pg_dump` client using the verified migration endpoint, TLS, and secret-safe input. Do not put credentials in command history or logs. Store the dump in encrypted, access-controlled off-site storage and calculate a checksum.
3. Validate the dump is readable (for example, list its archive contents) and restore it into a **separate disposable Supabase project** or isolated compatible PostgreSQL environment. Verify migration revision, required schema, representative counts, roles/grants, RLS policies, triggers, and functions there. Do not test restore against the live project.
4. Record that Supabase database backups do not contain Storage object bytes. They preserve database metadata only; if a full recovery objective includes customer documents, define a separate Storage backup/retention procedure.
5. Keep a tested restore point and rollback owner available during the migration window. Do not depend only on a snapshot whose restore path has never been exercised.

Supabase currently documents automatic daily backups for Pro, Team, and Enterprise projects, with plan-dependent retention; PITR is an add-on and has its own restore window. The project's plan and active backup mode are not known here, so managed backup availability cannot be inferred. See [Supabase Database Backups](https://supabase.com/docs/guides/platform/backups) and [Supabase backup and restore using the CLI](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore).

The current Supabase backup documentation also says enabling PITR replaces daily backups, so verify which mode is active instead of assuming both exist. Managed restore points and logical dumps should be evaluated against the recovery objective. Supabase database backups do not contain Storage object bytes, as noted above.

## 6. Can 0008 and 0009 be applied sequentially?

**Alembic sequencing:** Yes, the source chain is linear: `0007 -> 0008 -> 0009`. If the database is at 0007, `alembic upgrade 0009_custom_document_number_patterns` will execute both 0008 and 0009. It cannot correctly mark 0009 as current while skipping 0008. This is consistent with the live revision supplied for this review.

**Operational/security readiness:** Not yet. Before a live sequential upgrade:

1. Resolve the signed/trusted identity-context design. Do not treat 0008's trigger as a secure Owner authorization boundary while it trusts raw GUC identity.
2. On a disposable restored copy, rehearse the exact 0008 and 0009 upgrade chain with the same PostgreSQL major version and relevant Supabase role setup.
3. Run read-only preflight checks for role values, ownerless organizations, existing function/trigger/constraint names, and data size.
4. Verify function ownership/permissions and test bootstrap, Owner promotion/demotion, final-Owner guard, deactivation guard, RLS isolation, and rollback behavior against PostgreSQL. Existing source/mock tests do not establish trigger behavior.
5. Verify and test a recoverable backup as described above.

No production migration should proceed until these conditions are met. 0009 alone is not a safe bypass around 0008's dependency.

## 7. Rollback considerations

- **0009 downgrade:** Drops the four settings columns and loses all custom format/suffix configuration. Existing issued document numbers and `document_sequences` rows remain. If the newer application code still expects the columns, it will fail against the downgraded schema; application code and schema must be rolled back together.
- **0008 downgrade:** Drops the two triggers and their functions and removes the role check constraint. It does not rewrite existing memberships, users, invoices, quotations, or organization data. It removes database-enforced Owner and last-active-Owner safeguards, leaving only application-layer checks and the prior RLS behavior. Downgrading therefore reduces protection.
- **Data/backup rollback:** A schema downgrade is not a substitute for a tested backup restore. A full point-in-time restore can discard records written after its target time. Supabase restoration may cause downtime and must be planned.
- **Recommended rollback posture:** Prefer forward repair for any post-migration issue. Keep a tested pre-migration backup and a documented restore decision process. Do not run `downgrade` against production as an exploratory rollback.

## 8. Evidence reviewed and limits

Reviewed source includes migrations 0001, 0006, 0007, 0008, and 0009; `backend/app/models/entities.py`; `backend/app/core/rls.py`; `backend/app/services/auth_service.py`; `backend/app/services/org_service.py`; `backend/app/repositories/org_repo.py`; owner-authorization tests; backup documentation and script.

The owner authorization tests are isolated service mocks and source assertions. They do not execute migration 0008's PL/pgSQL triggers against PostgreSQL. This task made no database connection, ran no SQL, and did not verify live backup availability.

## 9. Final recommendation

**NO-GO for live application of 0008/0009 at this time.** First establish a non-forgeable authorization context or otherwise remove the runtime role's ability to assert arbitrary actor/tenant GUCs, verify a recoverable backup, inspect live preflight data, and rehearse both migrations on a disposable restored project. The source chain can then be applied sequentially as one reviewed upgrade, with both revisions and trigger behavior verified afterward.
