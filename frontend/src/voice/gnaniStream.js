import { authHeaders, withSession } from '../api.js'
// Gnani streaming, through Pramana's server (the key stays there):
//  * streamTTS: Timbre audio arrives as raw 16-bit PCM chunks and starts playing with the first one;
//  * openSTT:   a WebSocket that takes 16 kHz PCM while the student speaks and returns one transcript per segment.
// Callers fall back to the REST endpoints (/api/voice/tts, /api/voice/stt) when either fails.

/**
 * Play Timbre speech as it streams. Resolves when playback starts ({stop, done, rate}); rejects before any audio if
 * streaming is unavailable, so the caller can fall back.
 */
export async function streamTTS(body, { onFirstAudio } = {}) {
  const res = await fetch('/api/voice/tts/stream', { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) })
  if (!res.ok || !res.body) throw new Error(`stream ${res.status}`)
  const rate = +(res.headers.get('X-Sample-Rate') || 24000)
  const ctx = new (window.AudioContext || window.webkitAudioContext)()
  if (ctx.state === 'suspended') await ctx.resume()
  const reader = res.body.getReader()
  let head = 0
  let carry = new Uint8Array(0)
  const sources = new Set()
  let stopped = false
  let finishedReading = false
  let resolveDone
  const done = new Promise((r) => { resolveDone = r })
  const maybeDone = () => { if (finishedReading && !sources.size) { resolveDone(); ctx.close().catch(() => {}) } }
  const playBytes = (bytes) => {
    const n = bytes.length >> 1
    if (!n) return
    const f = new Float32Array(n)
    const v = new DataView(bytes.buffer, bytes.byteOffset, n * 2)
    for (let i = 0; i < n; i++) f[i] = v.getInt16(i * 2, true) / 0x8000
    const buf = ctx.createBuffer(1, n, rate)
    buf.copyToChannel(f, 0)
    const src = ctx.createBufferSource()
    src.buffer = buf
    src.connect(ctx.destination)
    head = Math.max(head, ctx.currentTime + 0.03)
    src.start(head)
    head += buf.duration
    sources.add(src)
    src.onended = () => { sources.delete(src); maybeDone() }
  }
  const first = await reader.read()
  if (first.done || !first.value?.length) { ctx.close().catch(() => {}); throw new Error('no audio') }
  const feed = (chunk) => {
    const all = new Uint8Array(carry.length + chunk.length)
    all.set(carry); all.set(chunk, carry.length)
    const even = all.length - (all.length % 2)
    carry = all.slice(even)
    playBytes(all.subarray(0, even))
  }
  feed(first.value)
  onFirstAudio?.()
  ;(async () => {
    try {
      for (;;) {
        const { value, done: end } = await reader.read()
        if (end || stopped) break
        feed(value)
      }
    } catch { /* network cut: play what arrived */ }
    finishedReading = true
    maybeDone()
  })()
  const startedAt = ctx.currentTime
  return {
    rate,
    done,
    elapsed: () => ctx.currentTime - startedAt,
    total: () => head - startedAt,
    stop() {
      stopped = true
      reader.cancel().catch(() => {})
      sources.forEach((s) => { try { s.stop() } catch { /* already */ } })
      sources.clear(); finishedReading = true; resolveDone(); ctx.close().catch(() => {})
    },
  }
}

/** Streaming Prisma STT. Resolves once the socket is open. */
export function openSTT({ role, userId, languages, previousText, onTranscript, onSpeechStart, onClose }) {
  return new Promise((resolve, reject) => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const qs = new URLSearchParams({ role, user_id: userId || '', languages: languages || 'hi-IN,en-IN', previous_text: (previousText || '').slice(-300) })
    const ws = new WebSocket(withSession(`${proto}://${location.host}/api/voice/stt/stream?${qs}`))
    ws.binaryType = 'arraybuffer'
    let opened = false
    let pending = new Int16Array(0)
    ws.onmessage = (e) => {
      let m
      try { m = JSON.parse(e.data) } catch { return }
      if (m.type === 'connected') { opened = true; resolve(api) }
      else if (m.type === 'speech_start') onSpeechStart?.()
      else if (m.type === 'transcript' && m.text?.trim()) onTranscript?.(m.text.trim(), m)
      else if (m.type === 'error' && !opened) reject(new Error(m.message || 'streaming STT error'))
    }
    ws.onerror = () => { if (!opened) reject(new Error('could not open streaming STT')) }
    ws.onclose = () => { if (!opened) reject(new Error('streaming STT closed')); onClose?.() }
    setTimeout(() => { if (!opened) { try { ws.close() } catch { /* */ } reject(new Error('streaming STT timeout')) } }, 6000)
    const api = {
      // 16 kHz float frames -> 16-bit PCM, sent in 512-sample (1,024-byte) frames as Prisma expects
      send(f32) {
        if (ws.readyState !== 1) return
        const pcm = new Int16Array(f32.length)
        for (let i = 0; i < f32.length; i++) { const s = Math.max(-1, Math.min(1, f32[i])); pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff }
        const all = new Int16Array(pending.length + pcm.length)
        all.set(pending); all.set(pcm, pending.length)
        let o = 0
        while (all.length - o >= 512) { ws.send(all.slice(o, o + 512).buffer); o += 512 }
        pending = all.slice(o)
      },
      commit() { if (ws.readyState === 1) ws.send(JSON.stringify({ type: 'commit' })) },
      close() { try { ws.close() } catch { /* already */ } },
      get open() { return ws.readyState === 1 },
    }
  })
}
