// Use the same-origin Vite/Nginx /api proxy and attach the current login token.
export default function apiFetch(url, options = {}) {
  const token = localStorage.getItem('cnrs_auth_token');
  const headers = { ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(url, { ...options, headers });
}
