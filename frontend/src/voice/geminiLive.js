import { api } from '../api.js'

// Gemini Live: one WebSocket from the browser straight to Gemini (mic audio up, Guru's voice down), with
// Gemini's own voice-activity detection and barge-in. Much lower latency than upload-then-transcribe.
//
// Live is only the voice. For every utterance Gemini calls the tool `respond(utterance)`; we hand the text to
// `onUtterance`, which asks Pramana's server what to say, and the answer goes back as the tool result for Gemini to
// speak verbatim. `say(text)` makes Gemini read a line Guru wants to say unprompted (a greeting, a typed reply).
//
// Audio formats (Live API): input 16-bit little-endian PCM at 16 kHz; output 16-bit PCM at 24 kHz.

const IN_RATE = 16000
const OUT_RATE = 24000
const CHUNK = 1024              // 64 ms of 16 kHz audio per message

const WORKLET = `class PramanaMic extends AudioWorkletProcessor {
  process(inputs) { const ch = inputs[0] && inputs[0][0]; if (ch) this.port.postMessage(ch.slice(0)); return true }
}
registerProcessor('pramana-mic', PramanaMic)`

function downsample(buf, from, to) {
  if (from === to) return buf
  const ratio = from / to
  const out = new Float32Array(Math.floor(buf.length / ratio))
  for (let i = 0; i < out.length; i++) {
    const s = Math.floor(i * ratio), e = Math.min(buf.length, Math.floor((i + 1) * ratio))
    let sum = 0
    for (let j = s; j < e; j++) sum += buf[j]
    out[i] = sum / Math.max(1, e - s)
  }
  return out
}

function toBase64Pcm(f32) {
  const bytes = new Uint8Array(f32.length * 2)
  const v = new DataView(bytes.buffer)
  for (let i = 0; i < f32.length; i++) {
    const s = Math.max(-1, Math.min(1, f32[i]))
    v.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true)
  }
  let bin = ''
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000))
  return btoa(bin)
}

function fromBase64Pcm(b64) {
  const bin = atob(b64)
  const n = bin.length >> 1
  const out = new Float32Array(n)
  for (let i = 0; i < n; i++) {
    let x = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8)
    if (x >= 0x8000) x -= 0x10000
    out[i] = x / 0x8000
  }
  return out
}

/**
 * Open a Gemini Live voice session.
 * @param {object} o
 * @param {'agent'|'signin'} o.purpose
 * @param {(utterance: string, transcript: string) => Promise<string|null>} o.onUtterance  returns what Guru says
 * @param {(text: string) => void} [o.onUserCaption]   live transcript of what the user is saying
 * @param {(state: string) => void} [o.onState]        'listening' | 'hearing' | 'thinking' | 'speaking'
 * @param {(rms: number) => void} [o.onLevel]
 * @param {(reason: string) => void} [o.onClose]
 * @returns {Promise<{say: (text: string) => void, interrupt: () => void, close: () => void, readonly open: boolean}>}
 */
export async function openLive({ purpose = 'agent', onUtterance, onUserCaption, onState, onLevel, onClose, onMetric, onInterrupted }) {
  const tok = await api.post('/api/voice/live/token', { purpose })
  const ws = new WebSocket(`${tok.ws_url}?access_token=${encodeURIComponent(tok.token)}`)
  const marker = tok.say_marker || '[[SAY]]'
  let open = false
  let closed = false

  // ---- playback (24 kHz PCM chunks scheduled back to back)
  const outCtx = new (window.AudioContext || window.webkitAudioContext)()
  let playHead = 0
  const sources = new Set()
  let speaking = false
  let lastSpokeAt = 0
  const setSpeaking = (on) => { if (on !== speaking) { speaking = on; if (!on) lastSpokeAt = performance.now(); onState?.(on ? 'speaking' : 'listening') } }
  const play = (b64) => {
    const pcm = fromBase64Pcm(b64)
    if (!pcm.length) return
    const buf = outCtx.createBuffer(1, pcm.length, OUT_RATE)
    buf.copyToChannel(pcm, 0)
    const src = outCtx.createBufferSource()
    src.buffer = buf
    src.connect(outCtx.destination)
    playHead = Math.max(playHead, outCtx.currentTime + 0.02)
    src.start(playHead)
    playHead += buf.duration
    sources.add(src)
    setSpeaking(true)
    src.onended = () => { sources.delete(src); if (!sources.size) setSpeaking(false) }
  }
  const stopPlayback = () => {
    sources.forEach((s) => { try { s.stop() } catch { /* already */ } })
    sources.clear(); playHead = 0; setSpeaking(false)
  }

  // ---- microphone (resampled to 16 kHz, sent in 64 ms chunks)
  let stream, inCtx, node, srcNode
  const startMic = async () => {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
    inCtx = new (window.AudioContext || window.webkitAudioContext)()
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }))
    await inCtx.audioWorklet.addModule(url)
    URL.revokeObjectURL(url)
    srcNode = inCtx.createMediaStreamSource(stream)
    node = new AudioWorkletNode(inCtx, 'pramana-mic')
    let pending = new Float32Array(0)
    // Echo gate: while Guru is talking (and for a moment after), quiet input is sent as silence, so Guru's own voice
    // leaking from the speaker never trips Gemini's barge-in. A person talking over Guru is much louder than the echo,
    // opens the gate (with ~200 ms of pre-roll so the first syllable survives), and still interrupts.
    let floor = 0.006, openUntil = 0
    const ring = []
    node.port.onmessage = (e) => {
      let d = downsample(e.data, inCtx.sampleRate, IN_RATE)
      let s = 0; for (let i = 0; i < e.data.length; i++) s += e.data[i] * e.data[i]
      const rms = Math.sqrt(s / e.data.length)
      onLevel?.(rms)
      const now = performance.now()
      const guarded = speaking || now - lastSpokeAt < 600
      if (!guarded) { if (rms < floor * 3) floor = rms < floor ? floor * 0.9 + rms * 0.1 : floor * 0.995 + rms * 0.005 }
      else {
        if (rms > Math.max(floor * 6, 0.045)) {
          if (now > openUntil && ring.length) { const pre = ring.splice(0); const tot = pre.reduce((n, x) => n + x.length, 0); const all = new Float32Array(tot + d.length); let o = 0; pre.forEach((x) => { all.set(x, o); o += x.length }); all.set(d, o); d = all }
          openUntil = now + 450
        }
        if (now > openUntil) { ring.push(d); while (ring.length > 6) ring.shift(); d = new Float32Array(d.length) }
      }
      const merged = new Float32Array(pending.length + d.length)
      merged.set(pending); merged.set(d, pending.length)
      pending = merged
      while (pending.length >= CHUNK && open && ws.readyState === 1) {
        ws.send(JSON.stringify({ realtimeInput: { audio: { data: toBase64Pcm(pending.subarray(0, CHUNK)), mimeType: `audio/pcm;rate=${IN_RATE}` } } }))
        pending = pending.slice(CHUNK)
      }
    }
    srcNode.connect(node)
    if (inCtx.state === 'suspended') await inCtx.resume()
    if (outCtx.state === 'suspended') await outCtx.resume()
  }

  // ---- one conversational turn
  let turn = { tool: false, audio: false, heard: '' }
  const newTurn = () => { turn = { tool: false, audio: false, heard: '' } }
  // latency: end of the user's speech -> first audible reply; user speech start -> playback stopped (barge-in)
  let speechEndAt = 0
  let speechStartAt = 0
  let spoken = ''                      // what Guru has said so far in the current reply (output transcription)

  const say = (text) => {
    if (!text || !open) return
    ws.send(JSON.stringify({ clientContent: { turns: [{ role: 'user', parts: [{ text: `${marker} ${text}` }] }], turnComplete: true } }))
  }

  const cancelled = new Set()
  const handleToolCall = async (call) => {
    turn.tool = true
    onState?.('thinking')
    const utter = String(call.args?.utterance || turn.heard || '').trim()
    let reply = ''
    try { reply = (await onUtterance(utter, turn.heard.trim())) || '' } catch (e) { reply = '' }
    if (ws.readyState === 1 && !cancelled.has(call.id)) {     // a cancelled call (the user moved on) gets no late answer
      ws.send(JSON.stringify({ toolResponse: { functionResponses: [{ id: call.id, name: call.name, response: { say: reply } }] } }))
    }
  }

  const onMessage = async (ev) => {
    const raw = typeof ev.data === 'string' ? ev.data : await ev.data.text()
    let m
    try { m = JSON.parse(raw) } catch { return }
    if (m.setupComplete) { open = true; ready?.(); return }
    if (m.toolCall?.functionCalls) { for (const c of m.toolCall.functionCalls) handleToolCall(c); return }
    if (m.toolCallCancellation?.ids) { m.toolCallCancellation.ids.forEach((id) => cancelled.add(id)); return }
    const sc = m.serverContent
    if (!sc) { if (m.goAway) onClose?.('goaway'); return }
    if (sc.interrupted) {
      const was = speaking
      stopPlayback(); onState?.('hearing')
      if (speechStartAt) onMetric?.('interrupt', performance.now() - speechStartAt)
      if (was) onInterrupted?.(spoken)
      spoken = ''
    }
    if (m.voiceActivity?.type === 'ACTIVITY_START' || sc.voiceActivity?.type === 'ACTIVITY_START') speechStartAt = performance.now()
    if (m.voiceActivity?.type === 'ACTIVITY_END' || sc.voiceActivity?.type === 'ACTIVITY_END') speechEndAt = performance.now()
    if (sc.outputTranscription?.text) spoken += sc.outputTranscription.text
    if (sc.inputTranscription?.text) {
      if (!turn.heard && speaking) speechStartAt = performance.now()
      turn.heard += sc.inputTranscription.text; onUserCaption?.(turn.heard.trim()); speechEndAt = performance.now()
      if (!speaking) onState?.('hearing')
    }
    for (const p of sc.modelTurn?.parts || []) {
      if (!p.inlineData?.data) continue
      if (!turn.audio && speechEndAt) { onMetric?.('first_audio', performance.now() - speechEndAt); speechEndAt = 0 }
      if (!turn.audio) spoken = ''
      turn.audio = true; play(p.inlineData.data)
    }
    if (sc.turnComplete) {
      // Safety net: Gemini heard words but neither called `respond` nor spoke. Ask Pramana ourselves, then speak.
      if (!turn.tool && !turn.audio && turn.heard.trim()) {
        const heard = turn.heard.trim()
        newTurn()
        onState?.('thinking')
        try { say(await onUtterance(heard, heard)) } catch { /* nothing to say */ }
        return
      }
      newTurn()
      if (!speaking) onState?.('listening')
    }
  }

  let ready
  const connected = new Promise((resolve, reject) => {
    ready = resolve
    ws.onopen = () => ws.send(JSON.stringify(tok.setup))
    ws.onerror = () => { if (!open) reject(new Error('Could not connect to Gemini Live')) }
    ws.onclose = (e) => {
      const was = open
      open = false
      if (!was) reject(new Error(`Gemini Live closed: ${e.reason || e.code}`))
      if (!closed) { closed = true; cleanup(); onClose?.(e.reason || String(e.code)) }
    }
  })
  ws.onmessage = onMessage

  const cleanup = () => {
    stopPlayback()
    try { node?.disconnect(); srcNode?.disconnect() } catch { /* already */ }
    stream?.getTracks().forEach((t) => t.stop())
    inCtx?.close().catch(() => {}); outCtx.close().catch(() => {})
  }
  const close = () => { if (closed) return; closed = true; open = false; try { ws.close() } catch { /* already */ } cleanup() }

  const timeout = setTimeout(() => { if (!open) close() }, 8000)
  try {
    await connected
    await startMic()
  } catch (e) {
    close()
    throw e
  } finally {
    clearTimeout(timeout)
  }
  onState?.('listening')
  return { say, interrupt: stopPlayback, close, get open() { return open }, model: tok.model }
}
