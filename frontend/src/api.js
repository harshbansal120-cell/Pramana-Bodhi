import { useCallback, useRef, useState } from 'react'
import { isDemo } from './demo/state.js'

// ---- the session: a server-issued token bound to the signed-in user (backend/pramana/auth.py) ----------------------
let token = null
try { if (!isDemo()) token = localStorage.getItem('pramana.token') } catch { /* storage unavailable */ }

export function sessionToken() { return token }
export function setSessionToken(t) {
  token = t || null
  if (isDemo()) return                    // Demo Mode: the fake demo token never touches the real app's storage
  try { if (token) localStorage.setItem('pramana.token', token); else localStorage.removeItem('pramana.token') } catch { /* storage */ }
}
/** Headers for raw fetch() calls (TTS audio, metrics). */
export function authHeaders(extra = {}) { return token ? { ...extra, 'X-Pramana-Session': token } : extra }
/** URLs that cannot carry a header (<audio src>, WebSocket) carry the token as ?session=. */
export function withSession(url) {
  return token ? `${url}${url.includes('?') ? '&' : '?'}session=${encodeURIComponent(token)}` : url
}
/** Sign in as this profile: every later request acts as this user only. */
export async function startSession(role, userId) {
  const r = await request('POST', '/api/auth/session', { role, user_id: userId }, false, true)
  setSessionToken(r.token)
  return r
}
function savedIdentity() {
  try { return JSON.parse(localStorage.getItem('pramana.session') || 'null') } catch { return null }
}

// Thin fetch wrapper. Errors carry the server's message so the UI can show it verbatim.
async function request(method, path, body, isForm, noRetry) {
  const opts = { method, headers: authHeaders() }
  if (body && isForm) opts.body = body
  else if (body) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  const res = await fetch(path, opts)
  if (res.status === 401 && !noRetry && !path.startsWith('/api/auth/')) {
    // the token expired or the server's session store was reset: sign the same profile in again once, then retry
    const who = savedIdentity()
    if (who?.role && who?.id) {
      try { await startSession(who.role, who.id); return request(method, path, body, isForm, true) } catch { /* fall through */ }
    }
  }
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* not JSON */ }
    const err = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
    err.status = res.status
    throw err
  }
  return res.json()
}

export const api = {
  get: (path) => request('GET', path),
  post: (path, body) => request('POST', path, body),
  patch: (path, body) => request('PATCH', path, body),
  del: (path) => request('DELETE', path),           // checks res.ok like the others (bare fetch DELETEs did not)
  upload: (path, form) => request('POST', path, form, true),
}

/**
 * One pattern for actions that change something (send, publish, create, save): a busy flag per action, the error
 * shown instead of swallowed, and a second click while the first is still running ignored (no duplicate sends).
 *   const act = useAction();  <button disabled={act.busy === 'send'} onClick={() => act.run('send', () => api.post(...))}>
 *   {act.error && <p className="note bad">{act.error}</p>}
 */
export function useAction() {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')
  const inflight = useRef(new Set())
  const run = useCallback(async (key, fn) => {
    if (inflight.current.has(key)) return undefined
    inflight.current.add(key)
    setBusy(key)
    setError('')
    try {
      return await fn()
    } catch (e) {
      setError(e?.message || String(e))
      return undefined
    } finally {
      inflight.current.delete(key)
      setBusy((b) => (b === key ? null : b))
    }
  }, [])
  return { run, busy, error, setError }
}

export const pct = (x) => `${Math.round((x ?? 0) * 100)}%`

// Mastery colour scale shared by the map, bars and chips.
export function masteryColor(p) {
  if (p == null) return '#d6d3d1'
  if (p < 0.4) return '#e5796b'
  if (p < 0.6) return '#eeb155'
  if (p < 0.85) return '#b5cf6b'
  return '#5fb37a'
}

// every language Guru speaks -> the browser's language tag (the old map knew only English and Hindi)
export const SPEECH_BCP = { en: 'en-IN', hinglish: 'hi-IN', hi: 'hi-IN', mr: 'mr-IN', bn: 'bn-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN',
  ml: 'ml-IN', gu: 'gu-IN', pa: 'pa-IN', or: 'or-IN' }

/** A page is about to use the microphone itself (dictation): the hands-free voice dock stops listening first. */
export function claimMic() {
  window.dispatchEvent(new CustomEvent('pramana:mic-claim'))
}

export function speak(text, lang) {
  if (!('speechSynthesis' in window)) return false
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text)
  u.lang = SPEECH_BCP[lang] || (/^[a-z]{2}-IN$/.test(lang || '') ? lang : 'hi-IN')
  window.speechSynthesis.speak(u)
  return true
}
