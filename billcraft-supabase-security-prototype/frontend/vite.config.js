import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { validateFrontendConfiguration } from './src/supabaseConfig.js';

export default defineConfig(({ mode }) => {
  // Values are validated but never logged. VITE_ values are public build inputs.
  const env = loadEnv(mode, process.cwd(), '');
  validateFrontendConfiguration(env);
  return { plugins: [react()] };
});
