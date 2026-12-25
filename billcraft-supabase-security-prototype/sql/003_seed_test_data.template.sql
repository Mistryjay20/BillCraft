-- TEMPLATE ONLY. Run only in the disposable prototype project after creating two
-- Auth users through the React app. Replace both UUID placeholders with those
-- test users' Auth IDs. Never use real customer data or production identifiers.

begin;

insert into proto_private.organizations (id, name) values
  ('20000000-0000-4000-8000-000000000001', 'Prototype Organization A'),
  ('20000000-0000-4000-8000-000000000002', 'Prototype Organization B');

insert into proto_private.organization_memberships (organization_id, user_id, role) values
  ('20000000-0000-4000-8000-000000000001', 'REPLACE_WITH_TEST_USER_A_UUID', 'Owner'),
  ('20000000-0000-4000-8000-000000000001', 'REPLACE_WITH_TEST_USER_B_UUID', 'Staff'),
  ('20000000-0000-4000-8000-000000000002', 'REPLACE_WITH_TEST_USER_B_UUID', 'Owner');

insert into proto_api.tenant_records (organization_id, label) values
  ('20000000-0000-4000-8000-000000000001', 'Synthetic record A'),
  ('20000000-0000-4000-8000-000000000002', 'Synthetic record B');

commit;
