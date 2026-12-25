const rawApiBase = (import.meta.env?.VITE_API_BASE_URL || '/api/v1').trim();

export const API_BASE_URL = rawApiBase.replace(/\/+$/, '') || '/api/v1';

export const SHOW_DEMO_CREDENTIALS = Boolean(
  import.meta.env?.DEV && import.meta.env?.VITE_SHOW_DEMO_CREDENTIALS === 'true'
);
