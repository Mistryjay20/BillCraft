import { createClient } from '@supabase/supabase-js';
import { validateFrontendConfiguration } from './supabaseConfig.js';

const env = import.meta.env;
const configurationReady = validateFrontendConfiguration(env);
const url = env.VITE_SUPABASE_URL;
const publishableKey = env.VITE_SUPABASE_PUBLISHABLE_KEY;

export { configurationReady };

export const supabase = configurationReady
  ? createClient(url, publishableKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    })
  : null;
