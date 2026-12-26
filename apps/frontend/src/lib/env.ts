const DEFAULT_API_BASE_URL = 'http://localhost:8000';

export const env = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/+$/, ''),
  appVersion: import.meta.env.VITE_APP_VERSION || '0.1.0',
  supabaseUrl: (import.meta.env.VITE_SUPABASE_URL || '').trim(),
  supabasePublishableKey: (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || '').trim(),
} as const;
