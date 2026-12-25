# Deferred membership RPC security design

This checkpoint does not implement a membership RPC. The following is the review contract for a later checkpoint.

## Proposed narrow operation

`proto_api.change_member_role(organization_id uuid, target_user_id uuid, new_role text)`

- Caller: `authenticated` only.
- Actor: `auth.uid()` from the verified Supabase request JWT; never accept actor ID from input or user metadata.
- Authorization: actor must have an active `Owner` membership in the requested organization.
- Allowed transition in this prototype: change a non-Owner target to `Admin`, `Staff`, or `Viewer`. Reject Owner assignment and any operation against an Owner target.
- Locking: lock the organization row first, then re-read actor and target membership within the same transaction.
- Audit: update and audit insert commit or roll back together.
- Function: narrowly scoped, fixed empty `search_path`, fully qualified references, exact typed signature. No arbitrary SQL/table selector.
- Owner role: dedicated `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS` role, not table owner, minimum table grants and explicit RLS policy. Verify these attributes in the disposable project first.
- Grants: revoke execute from `PUBLIC` and `anon`; grant execute only to `authenticated` after review.

## Blocking questions for independent review

1. Can the disposable Supabase project's migration role assign the function to the restricted owner role without granting that role to PostgREST's `authenticator` or `authenticated` roles?
2. Do owner-role RLS policies permit only the membership/audit reads and writes required by this exact function?
3. Does the locking order serialize concurrent membership changes without weakening tenant isolation?
4. Can the audit row be written atomically while preventing direct callers from forging audit events?
5. Are default `PUBLIC EXECUTE` grants removed for this function and future functions?

If any answer requires a `BYPASSRLS` function owner or broad direct table access, stop and revise the design.
