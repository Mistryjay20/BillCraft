const PUBLISHABLE_KEY = /^sb_publishable_[A-Za-z0-9_-]{1,256}$/;

function decodeBase64UrlSegment(value) {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=');
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

export function isSafeSupabaseApiKey(value) {
  if (typeof value !== 'string' || !value || value.trim() !== value) return false;
  if (PUBLISHABLE_KEY.test(value)) return true;
  if (value.startsWith('sb_secret_')) return false;

  const parts = value.split('.');
  if (parts.length !== 3 || parts.some((part) => !part)) return false;
  try {
    const header = decodeBase64UrlSegment(parts[0]);
    const claims = decodeBase64UrlSegment(parts[1]);
    // Legacy anon JWTs are accepted only as a low-privilege key shape. The API
    // gateway still validates their signature; this parser never authenticates them.
    return header?.alg === 'HS256' && header?.typ === 'JWT' &&
      claims?.iss === 'supabase' && claims?.role === 'anon' &&
      Number.isInteger(claims?.exp);
  } catch {
    return false;
  }
}

export function isExpectedProjectUrl(url, expectedHost) {
  if (typeof url !== 'string' || typeof expectedHost !== 'string' || !expectedHost) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && parsed.hostname === expectedHost &&
      parsed.host === expectedHost && parsed.pathname === '/' &&
      parsed.search === '' && parsed.hash === '' && !parsed.username && !parsed.password;
  } catch {
    return false;
  }
}

export function validateFrontendConfiguration(env) {
  if (env.VITE_SUPABASE_SERVICE_ROLE_KEY || env.VITE_SUPABASE_SECRET_KEY ||
      env.SUPABASE_SERVICE_ROLE_KEY || env.SUPABASE_SECRET_KEY) {
    throw new Error('Invalid Supabase frontend configuration.');
  }
  const url = env.VITE_SUPABASE_URL?.trim();
  const host = env.VITE_SUPABASE_PROJECT_HOST?.trim().toLowerCase();
  const key = env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim();
  const configured = Boolean(url || host || key);
  if (!configured) return false;
  if (!url || !host || !key || !isExpectedProjectUrl(url, host) || !isSafeSupabaseApiKey(key)) {
    throw new Error('Invalid Supabase frontend configuration.');
  }
  return true;
}
