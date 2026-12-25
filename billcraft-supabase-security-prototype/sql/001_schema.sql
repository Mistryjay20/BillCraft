-- Apply only to a brand-new disposable Supabase project after reviewing the README.
-- This script does not create Auth users and does not include credentials.

do $$ begin
  if not exists (select 1 from pg_catalog.pg_roles where rolname = 'proto_rls_reader') then
    create role proto_rls_reader nologin nosuperuser nocreatedb nocreaterole noinherit nobypassrls;
  end if;
  if not exists (select 1 from pg_catalog.pg_roles where rolname = 'proto_rpc_owner') then
    create role proto_rpc_owner nologin nosuperuser nocreatedb nocreaterole noinherit nobypassrls;
  end if;
end $$;

create schema if not exists proto_private authorization postgres;
create schema if not exists proto_api authorization postgres;
revoke all on schema proto_private from public, anon, authenticated;
revoke all on schema proto_api from public, anon, authenticated;
grant usage on schema proto_api to authenticated;
grant usage on schema proto_private to authenticated, proto_rls_reader, proto_rpc_owner;

-- Prevent future objects created by postgres in these schemas from silently
-- becoming callable/readable through API roles. Grant access object-by-object.
alter default privileges for role postgres in schema proto_private
  revoke all on tables from public, anon, authenticated, service_role;
alter default privileges for role postgres in schema proto_private
  revoke all on sequences from public, anon, authenticated, service_role;
alter default privileges for role postgres in schema proto_private
  revoke execute on functions from public, anon, authenticated, service_role;
alter default privileges for role postgres in schema proto_api
  revoke all on tables from public, anon, authenticated, service_role;
alter default privileges for role postgres in schema proto_api
  revoke all on sequences from public, anon, authenticated, service_role;
alter default privileges for role postgres in schema proto_api
  revoke execute on functions from public, anon, authenticated, service_role;

create table if not exists proto_private.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(name) between 1 and 120),
  created_at timestamptz not null default now()
);

create table if not exists proto_private.organization_memberships (
  organization_id uuid not null references proto_private.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('Owner', 'Admin', 'Staff', 'Viewer')),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);

create table if not exists proto_private.audit_events (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references proto_private.organizations(id) on delete cascade,
  actor_user_id uuid not null references auth.users(id),
  event_type text not null,
  target_user_id uuid references auth.users(id),
  event_data jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists proto_api.tenant_records (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references proto_private.organizations(id) on delete cascade,
  label text not null check (length(label) between 1 and 120),
  created_at timestamptz not null default now()
);

alter table proto_private.organization_memberships enable row level security;
alter table proto_private.audit_events enable row level security;
alter table proto_api.tenant_records enable row level security;

revoke all on all tables in schema proto_private from public, anon, authenticated, proto_rls_reader, proto_rpc_owner;
revoke all on all tables in schema proto_api from public, anon, authenticated;
grant select on proto_private.organization_memberships to proto_rls_reader;
grant select on proto_api.tenant_records to authenticated;

-- Tables remain owned by postgres; helper/RPC roles must not own them or bypass RLS.
