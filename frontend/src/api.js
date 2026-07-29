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

/** Normalize a deploy API key (trim / strip accidental quotes). */
export function normalizeApiKey(key) {
  return String(key || '')
    .trim()
    .replace(/^['"]|['"]$/g, '')
    .trim()
}

/** Persist key for this browser tab (sessionStorage). Returns normalized key. */
export function persistApiKey(key) {
  const k = normalizeApiKey(key)
  if (typeof sessionStorage === 'undefined') return k
  if (k) sessionStorage.setItem('APP_API_KEY', k)
  else sessionStorage.removeItem('APP_API_KEY')
  return k
}

export function getStoredApiKey() {
  if (typeof sessionStorage === 'undefined') return ''
  return normalizeApiKey(sessionStorage.getItem('APP_API_KEY') || '')
}

export function apiUrl(path) {
  const p = path.startsWith('/') ? path : `/${path}`
  // Prefer /api prefix so SPA and reverse proxies share one convention
  const withApi = p.startsWith('/api') ? p : `/api${p}`
  return `${API_BASE}${withApi}`
}

/**
 * @param {string} path
 * @param {RequestInit & { apiKey?: string }} [options]
 */
export async function apiFetch(path, options = {}) {
  const { apiKey: apiKeyOpt, headers: initHeaders, ...rest } = options
  const headers = new Headers(initHeaders || {})

  if (rest.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  // Priority: explicit option → UI sessionStorage → build-time env (avoid for public)
  const key = normalizeApiKey(
    apiKeyOpt ||
      getStoredApiKey() ||
      import.meta.env.VITE_APP_API_KEY ||
      ''
  )

  if (key) {
    headers.set('X-API-Key', key)
    // Backend accepts either header
    if (!headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${key}`)
    }
  }

  const response = await fetch(apiUrl(path), { ...rest, headers })
  return response
}
