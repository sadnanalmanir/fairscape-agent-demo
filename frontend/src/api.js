/**
 * API client helpers for local (Vite proxy), Docker (nginx /api),
 * single-service production (same origin /api), and Vercel split deploy.
 *
 * VITE_API_BASE: absolute backend URL without trailing slash.
 * Required on Vercel (set in Project → Environment Variables, then redeploy).
 * Example: https://your-app.fastapicloud.dev
 */

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

// Help catch misconfigured Vercel builds (missing VITE_API_BASE).
if (import.meta.env.PROD && !API_BASE && typeof console !== 'undefined') {
  console.warn(
    '[fairscape-agent] VITE_API_BASE is empty. ' +
      'On Vercel, set it to your API origin (no trailing slash) and redeploy. ' +
      'Requests will go to this host /api/* and will fail unless an API is proxied here.'
  )
}

export function apiUrl(path) {
  const p = path.startsWith('/') ? path : `/${path}`
  // Prefer /api prefix so SPA and reverse proxies share one convention
  const withApi = p.startsWith('/api') ? p : `/api${p}`
  return `${API_BASE}${withApi}`
}

export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {})
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  // Optional shared secret (set in frontend env for private demos only;
  // prefer server-side protection via APP_API_KEY + user-entered key later).
  const key = import.meta.env.VITE_APP_API_KEY
  if (key) {
    headers.set('X-API-Key', key)
  }

  // Allow runtime key from sessionStorage (user pastes key in UI if needed)
  if (typeof sessionStorage !== 'undefined') {
    const runtimeKey = sessionStorage.getItem('APP_API_KEY')
    if (runtimeKey) {
      headers.set('X-API-Key', runtimeKey)
    }
  }

  const response = await fetch(apiUrl(path), { ...options, headers })
  return response
}
