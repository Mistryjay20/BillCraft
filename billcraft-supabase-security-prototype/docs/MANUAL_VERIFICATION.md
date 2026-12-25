# Manual verification checklist

All live steps are **pending** until a disposable Supabase project exists. Never substitute the BillCraft project.

## Setup evidence

- [ ] Project name and project URL identify the disposable project.
- [ ] Asymmetric Auth signing key is enabled; JWKS endpoint contains a public key for the active `kid`.
- [ ] Email/password Auth configuration and test-account confirmation behavior are recorded.
- [ ] Only `proto_api` is exposed; `proto_private` is not exposed.
- [ ] `proto_rls_reader` and `proto_rpc_owner` are non-login, non-superuser, non-bypass roles.
- [ ] `proto_rls_reader` does not own tables and has only membership lookup access.
- [ ] Authenticated has only the `proto_api` tenant-record SELECT grant; anon has no tenant table grant.
- [ ] RLS is enabled on `proto_api.tenant_records` and internal membership/audit tables.
- [ ] `sql/004_membership_rpc_PENDING.sql` has not been run; no membership RPC exists yet.

## Auth and proxy checks

- [ ] Create test user A and test user B through the React Auth screen.
- [ ] Confirm valid sign-in and sign-out; inspect that the session is managed by Supabase Auth.
- [ ] Use test user A's token to call the FastAPI route for Organization A; synthetic record A is returned.
- [ ] Use test user A's token to request Organization B; result is empty and record B is not returned.
- [ ] Use test user B's token for Organization A; result is limited to that user's active membership.
- [ ] Missing token, expired token, invalid signature, wrong issuer, wrong audience, wrong role, or invalid subject is rejected before PostgREST is called.
- [ ] With Auth/JWKS unavailable, protected routes fail closed and no decoded/unverified token claims are accepted.
- [ ] A PostgREST 401/403/5xx response does not leak its body or credentials in FastAPI response/logs.

## GUC spoof and direct-access checks

- [ ] Inspect policy/helper source: tenant policy uses `auth.uid()` and the membership table only; no `app.current_user_id`, `app.current_org_id`, or `app.context_mode` is referenced.
- [ ] Send fake request headers/body/query fields named `app.current_user_id` and `app.current_org_id`; confirm they do not affect RLS decisions.
- [ ] In an isolated SQL test session, set arbitrary `app.*` custom settings and confirm they do not alter the helper's `auth.uid()` membership result.
- [ ] Verify the FastAPI prototype has no `DATABASE_URL`, SQLAlchemy engine/session, or database driver dependency.
- [ ] Verify no service-role/secret key variable or request header exists in React or FastAPI configuration.

## Deferred RPC review gate

- [ ] Independently review `docs/MEMBERSHIP_RPC_REVIEW.md` before implementing the function.
- [ ] After approval and implementation, verify unauthorized actor, cross-organization, Owner-target, Owner-escalation, concurrency, rollback, audit atomicity, function owner attributes and execute grants.
