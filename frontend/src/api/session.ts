import { getBaseUrl, getToken } from './client';

const SESSION_KEYS = ['token', 'access_token', 'refresh_token', 'authenticated', 'user_email'];

/** Removes every trace of the signed-in user from this browser. */
export function clearSession(): void {
  for (const storage of [localStorage, sessionStorage]) {
    for (const key of SESSION_KEYS) storage.removeItem(key);
  }
}

/** Ends the session here and on the server, then opens the sign-in page. */
export async function logOut(go: (url: string) => void = (url) => window.location.assign(url)): Promise<void> {
  const token = getToken();
  clearSession();
  if (token) {
    // The server makes the token unusable. Being offline must not stop a log out.
    await fetch(`${getBaseUrl()}/api/auth/logout`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      keepalive: true,
      signal: AbortSignal.timeout(3000),
    }).catch(() => undefined);
  }
  go('auth.html');
}
