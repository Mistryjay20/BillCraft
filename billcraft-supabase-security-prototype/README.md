# BillCraft Supabase Security Prototype

This is an isolated, disposable prototype. It is not imported by BillCraft and must use a new Supabase project created only for this prototype. No project credentials or live Supabase integration are included.

## Security boundary

- React uses Supabase Auth and a publishable key.
- FastAPI verifies an asymmetric Supabase access token using the project's JWKS, then forwards the original token to PostgREST.
- PostgREST and PostgreSQL RLS authorize the request using `auth.uid()` and active organization membership.
- FastAPI has no PostgreSQL connection configuration and no service-role setting.
- The membership-management RPC is intentionally **not implemented** in this checkpoint. Its proposed contract and security gate are in `docs/MEMBERSHIP_RPC_REVIEW.md`.
- SQL is for a fresh disposable project only. Never run these scripts in BillCraft's existing or production project.

## Layout

- `frontend/` — React + Vite Auth UI and one protected read.
- `backend/` — FastAPI JWT verification and PostgREST forwarding.
- `sql/` — isolated schema, RLS helper/policies, and a seed template requiring test Auth user UUIDs.
- `docs/` — manual setup and verification checklist.

## Local prerequisites

- Python 3.11 or newer.
- Node.js 20 or newer.
- A disposable Supabase project; live checks remain pending until one exists.

No dependency installation was performed as part of this checkpoint. In a fresh prototype checkout, install only from `backend/requirements.txt` and `frontend/package.json` after reviewing them.

## Supabase setup (manual; disposable project only)

1. Create a new project with a name clearly identifying it as disposable. Do not reuse BillCraft's project.
2. Enable email/password Auth. For test-only accounts, either turn off email confirmation in this disposable project or configure a test mailbox and confirm both accounts.
3. Configure an asymmetric Auth signing key (ES256, RS256, or EdDSA supported by the backend allowlist) so FastAPI can validate tokens against the public JWKS endpoint. Do not copy a signing secret into this prototype.
4. In Data API settings, expose only `proto_api`. Do not expose `proto_private`.
5. Review default privileges. The setup scripts grant `authenticated` only the specific schema/table access used by the read test. Do not grant broad anonymous access.
6. Run `sql/001_schema.sql`, then `sql/002_rls.sql` in the disposable project's SQL editor. Verify the two helper roles are `NOLOGIN`, `NOSUPERUSER`, and `NOBYPASSRLS` before continuing.
7. Start the frontend and create two test users through its Auth form. No admin/service-role key is needed.
8. In the Auth dashboard, copy only the two test users' UUIDs. Replace the obvious placeholders in `sql/003_seed_test_data.template.sql`; run that script only in the disposable project.
9. Set local environment variables from the placeholder examples. The publishable key may be supplied to the frontend. FastAPI uses its own copy to call PostgREST. These are not secrets, but must be for the disposable project.
10. Run the local tests and then follow `docs/MANUAL_VERIFICATION.md`.

Do not run `sql/004_membership_rpc_PENDING.sql`: it is a review gate, not an executable migration. Implementing the RPC requires independent review of its function owner and RLS behavior.

## Run locally

From `backend/`, after installing the listed requirements and setting backend environment variables:

```powershell
uvicorn app.main:app --reload --port 8000
```

From `frontend/`, after installing its package manifest and setting its Vite variables:

```powershell
npm run dev
```

The health endpoint is local-only and does not check Supabase. Protected reads fail closed when configuration, JWT verification, or PostgREST is unavailable.

## Status

Automated local unit tests cover JWT verification and token forwarding using generated test keys and a mocked PostgREST transport. They do not prove Supabase RLS, Auth configuration, role attributes, function ownership, or live PostgREST behavior. Those checks are pending a disposable project.
