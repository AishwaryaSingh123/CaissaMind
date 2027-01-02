/* Shared browser token refresh for pages that use direct fetch calls. */
(function () {
  const API_BASE = (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') && window.location.port === '3000'
    ? `http://${window.location.hostname}:8000`
    : '';
  let refreshInFlight = null;

  function read(key) { return localStorage.getItem(key) || sessionStorage.getItem(key); }
  function savePair(data) {
    if (!data || !data.access_token || !data.refresh_token) return false;
    for (const storage of [localStorage, sessionStorage]) {
      storage.setItem('token', data.access_token);
      storage.setItem('access_token', data.access_token);
      storage.setItem('refresh_token', data.refresh_token);
    }
    return true;
  }
  function clearSession() {
    for (const storage of [localStorage, sessionStorage]) {
      for (const key of ['token', 'access_token', 'refresh_token', 'authenticated']) storage.removeItem(key);
    }
  }
  async function refresh() {
    if (refreshInFlight) return refreshInFlight;
    const refreshToken = read('refresh_token');
    if (!refreshToken) return false;
    refreshInFlight = fetch(`${API_BASE}/api/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken })
    }).then(async response => {
      if (!response.ok) return false;
      return savePair(await response.json());
    }).catch(() => false).finally(() => { refreshInFlight = null; });
    return refreshInFlight;
  }

  async function authenticatedFetch(url, options) {
    const opts = options || {};
    const headers = new Headers(opts.headers || {});
    const token = read('token') || read('access_token');
    if (token) headers.set('Authorization', `Bearer ${token}`);
    let response = await fetch(url, { ...opts, headers });
    if (response.status === 401 && await refresh()) {
      headers.set('Authorization', `Bearer ${read('token') || read('access_token')}`);
      response = await fetch(url, { ...opts, headers });
    }
    if (response.status === 401 && !window.location.pathname.endsWith('/auth.html')) {
      clearSession();
      window.location.href = 'auth.html';
    }
    return response;
  }

  window.AuthSession = { authenticatedFetch, refresh, savePair, clearSession, getToken: () => read('token') || read('access_token') };
})();
