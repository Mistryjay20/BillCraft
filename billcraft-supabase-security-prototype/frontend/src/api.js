import { supabase } from './supabase.js';

export async function fetchTenantRecords(organizationId) {
  if (!supabase) throw new Error('Supabase frontend configuration is missing.');
  const { data, error } = await supabase.auth.getSession();
  if (error || !data.session?.access_token) {
    throw new Error('Sign in before requesting tenant records.');
  }

  const query = new URLSearchParams({ organization_id: organizationId });
  const response = await fetch(
    `${import.meta.env.VITE_API_BASE_URL}/api/tenant-records?${query.toString()}`,
    { headers: { Authorization: `Bearer ${data.session.access_token}` } }
  );
  if (!response.ok) throw new Error(`Tenant read failed (${response.status}).`);
  return response.json();
}
