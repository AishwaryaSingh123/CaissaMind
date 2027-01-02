/**
 * TECHNICAL: Base HTTP client wrapper utilizing fetch API with JWT header injection,
 * safe error trapping, and base URL resolution.
 *
 * PLAIN ENGLISH: Handles sending network requests to the backend server with your login key attached.
 */

export interface ApiError {
  error: true;
  message: string;
  statusCode?: number;
}

export function getBaseUrl(): string {
  const metaEnv = (import.meta as unknown as { env?: Record<string, string> }).env;
  if (metaEnv?.VITE_API_BASE_URL) {
    return metaEnv.VITE_API_BASE_URL.replace(/\/+$/, '');
  }
  if (typeof window !== 'undefined') {
    const { hostname, port } = window.location;
    if ((hostname === 'localhost' || hostname === '127.0.0.1') && port === '3000') {
      return `http://${hostname}:8000`;
    }
  }
  // In production behind Nginx/Caddy/ALB, use same-origin relative paths (/api/...).
  return '';
}

export function getToken(): string | null {
  return localStorage.getItem('token') ||
         localStorage.getItem('access_token') ||
         sessionStorage.getItem('token') ||
         sessionStorage.getItem('access_token');
}

export function getAuthHeaders(): Record<string, string> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json'
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

let refreshInFlight: Promise<boolean> | null = null;

async function refreshTokens(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  const refreshToken = localStorage.getItem('refresh_token') || sessionStorage.getItem('refresh_token');
  if (!refreshToken) return false;
  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${getBaseUrl()}/api/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) return false;
      const pair = await response.json() as { access_token?: string; refresh_token?: string };
      if (!pair.access_token || !pair.refresh_token) return false;
      for (const storage of [localStorage, sessionStorage]) {
        storage.setItem('token', pair.access_token);
        storage.setItem('access_token', pair.access_token);
        storage.setItem('refresh_token', pair.refresh_token);
      }
      return true;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

export async function safeFetch<T>(endpoint: string, options: RequestInit = {}): Promise<T | ApiError> {
  try {
    const url = `${getBaseUrl()}${endpoint.startsWith('/') ? endpoint : '/' + endpoint}`;
    const headers = new Headers(getAuthHeaders());
    new Headers(options.headers).forEach((value, key) => headers.set(key, value));
    const responseOptions = { ...options, headers };

    let response = await fetch(url, responseOptions);
    if (response.status === 401 && await refreshTokens()) {
      const freshToken = getToken();
      if (freshToken) headers.set('Authorization', `Bearer ${freshToken}`);
      response = await fetch(url, responseOptions);
    }

    if (!response.ok) {
      const errorText = await response.text();
      let errorMsg = `HTTP Error ${response.status}: ${response.statusText}`;
      try {
        const jsonErr = JSON.parse(errorText);
        errorMsg = jsonErr.detail || jsonErr.message || errorMsg;
      } catch {
        // Use default text
      }

      console.error(`[API Error] ${options.method || 'GET'} ${url}`, errorMsg);
      return { error: true, message: errorMsg, statusCode: response.status };
    }

    const data = await response.json();
    return data as T;
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Network request failed';
    console.error(`[Network Error] ${endpoint}`, message);
    return { error: true, message };
  }
}
