// The API client: the session header, silent re-sign-in after a 401, and error messages. Runs with `npm test`.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SPEECH_BCP, api, authHeaders, setSessionToken, withSession } from './api.js'

const json = (status, body) => ({ ok: status < 400, status, statusText: 'x', json: async () => body })

describe('api client and session', () => {
  beforeEach(() => { localStorage.clear(); setSessionToken(null) })
  afterEach(() => { vi.unstubAllGlobals() })

  it('sends the session token on every request', async () => {
    setSessionToken('tok-1')
    const fetch = vi.fn(async () => json(200, { ok: true }))
    vi.stubGlobal('fetch', fetch)
    await api.get('/api/x')
    expect(fetch.mock.calls[0][1].headers['X-Pramana-Session']).toBe('tok-1')
    expect(authHeaders({ a: 1 })).toEqual({ a: 1, 'X-Pramana-Session': 'tok-1' })
    expect(withSession('/api/voice/personas/p/sample')).toBe('/api/voice/personas/p/sample?session=tok-1')
  })

  it('after a 401 it signs the same profile in again once and retries', async () => {
    localStorage.setItem('pramana.session', JSON.stringify({ role: 'student', id: 's1' }))
    setSessionToken('expired')
    const fetch = vi.fn()
      .mockResolvedValueOnce(json(401, { detail: 'sign in first' }))
      .mockResolvedValueOnce(json(200, { token: 'fresh' }))
      .mockResolvedValueOnce(json(200, { value: 42 }))
    vi.stubGlobal('fetch', fetch)
    expect(await api.get('/api/core/students/s1/state')).toEqual({ value: 42 })
    expect(fetch.mock.calls[1][0]).toBe('/api/auth/session')
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ role: 'student', user_id: 's1' })
    expect(fetch.mock.calls[2][1].headers['X-Pramana-Session']).toBe('fresh')
  })

  it('a refusal (403) is an error with the server message, and is not retried', async () => {
    const fetch = vi.fn(async () => json(403, { detail: 'not your record' }))
    vi.stubGlobal('fetch', fetch)
    await expect(api.get('/api/core/students/other/state')).rejects.toThrow('not your record')
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('knows every supported speech language', () => {
    for (const code of ['en', 'hinglish', 'hi', 'mr', 'bn', 'ta', 'te', 'kn', 'ml', 'gu', 'pa', 'or']) expect(SPEECH_BCP[code]).toMatch(/-IN$/)
  })
})
