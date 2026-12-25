-- Apply only after 001_schema.sql in the disposable project.

create policy proto_rls_reader_own_membership
  on proto_private.organization_memberships
  for select to proto_rls_reader
  using (user_id = (select auth.uid()) and is_active);

create or replace function proto_private.has_active_membership(p_organization_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from proto_private.organization_memberships as m
    where m.organization_id = p_organization_id
      and m.user_id = (select auth.uid())
      and m.is_active
  );
$$;

-- PostgreSQL requires the new owner to have CREATE on the containing schema.
-- Grant it only for ownership transfer, then remove it immediately.
grant create on schema proto_private to proto_rls_reader;
alter function proto_private.has_active_membership(uuid) owner to proto_rls_reader;
revoke create on schema proto_private from proto_rls_reader;
revoke all on function proto_private.has_active_membership(uuid) from public, anon, authenticated;
grant execute on function proto_private.has_active_membership(uuid) to authenticated;

create policy proto_tenant_records_member_read
  on proto_api.tenant_records
  for select to authenticated
  using (proto_private.has_active_membership(organization_id));

-- No anonymous table grants/policies and no INSERT/UPDATE/DELETE grants are made.
-- The helper only answers whether auth.uid() is an active member of the requested org.
