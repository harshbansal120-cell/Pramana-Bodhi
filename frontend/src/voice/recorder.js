// Continuous microphone capture cut into utterances by a voice-activity detector (VAD).
//
// Built for noisy classrooms and homes:
//  * the browser's own echo cancellation, noise suppression and auto gain are switched on;
//  * the VAD tracks the room's noise floor continuously and only opens when the level rises well above it,
//    for long enough to be speech (a door slam or a cough is too short);
//  * a pre-roll buffer keeps the ~350 ms before onset so first syllables are not clipped;
//  * while Guru is speaking ("guarded"), the threshold is raised so Guru's own voice leaking from the
//    speaker does not trigger it, but a child talking over Guru still does (barge-in);
//  * utterances are capped below Prisma's 30 s limit, resampled to 16 kHz mono and encoded as WAV.

const TARGET_RATE = 16000
const FRAME = 2048

function downsample(buf, from, to) {
  if (from === to) return buf
  const ratio = from / to
  const out = new Float32Array(Math.floor(buf.length / ratio))
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio)
    const end = Math.min(buf.length, Math.floor((i + 1) * ratio))
    let sum = 0
    for (let j = start; j < end; j++) sum += buf[j]
    out[i] = sum / Math.max(1, end - start)
  }
  return out
}

function encodeWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const v = new DataView(buffer)
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)) }
  str(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ')
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true)
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true)
  str(36, 'data'); v.setUint32(40, samples.length * 2, true)
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true)
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

export async function createRecorder({ onUtterance, onSpeechStart, onLevel, onFrame }) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  })
  const ctx = new (window.AudioContext || window.webkitAudioContext)()
  const src = ctx.createMediaStreamSource(stream)
  const node = ctx.createScriptProcessor(FRAME, 1, 1)
  const frameMs = (FRAME / ctx.sampleRate) * 1000

  let floor = 0.006            // running estimate of room noise (RMS)
  let speaking = false
  let paused = false
  let guarded = false
  let above = 0                // consecutive loud frames
  let quiet = 0                // consecutive quiet frames while speaking
  let voicedMs = 0
  let frames = []
  const pre = []               // pre-roll ring
  const PRE_FRAMES = Math.ceil(350 / frameMs)
  const ONSET_FRAMES = Math.ceil(160 / frameMs)
  const HANGOVER_FRAMES = Math.ceil(650 / frameMs)   // silence that ends an utterance; shorter = snappier replies
  const MAX_FRAMES = Math.floor(28000 / frameMs)

  const finish = () => {
    const keep = voicedMs >= 300
    const chunks = frames
    speaking = false; frames = []; above = 0; quiet = 0; voicedMs = 0
    if (!keep) return
    const len = chunks.reduce((a, c) => a + c.length, 0)
    const all = new Float32Array(len)
    let o = 0
    for (const c of chunks) { all.set(c, o); o += c.length }
    onUtterance && onUtterance(encodeWav(downsample(all, ctx.sampleRate, TARGET_RATE), TARGET_RATE))
  }

  node.onaudioprocess = (e) => {
    const data = new Float32Array(e.inputBuffer.getChannelData(0))
    let sum = 0
    for (let i = 0; i < data.length; i++) sum += data[i] * data[i]
    const rms = Math.sqrt(sum / data.length)
    const threshold = guarded ? Math.max(floor * 5, 0.035) : Math.max(floor * 3.2, 0.012)
    onLevel && onLevel(rms, speaking, threshold)
    if (paused) { pre.length = 0; return }
    if (onFrame) onFrame(downsample(data, ctx.sampleRate, TARGET_RATE))     // continuous 16 kHz audio for streaming STT
    if (!speaking) {
      // learn the noise floor only from non-speech frames; adapt faster downward than upward
      if (rms < threshold) floor = rms < floor ? floor * 0.9 + rms * 0.1 : floor * 0.995 + rms * 0.005
      pre.push(data); if (pre.length > PRE_FRAMES) pre.shift()
      above = rms > threshold ? above + 1 : 0
      if (above >= ONSET_FRAMES) {
        speaking = true
        frames = pre.splice(0)
        voicedMs = above * frameMs
        onSpeechStart && onSpeechStart()
      }
      return
    }
    frames.push(data)
    if (rms > threshold * 0.6) { quiet = 0; voicedMs += frameMs } else quiet += 1
    if (quiet >= HANGOVER_FRAMES || frames.length >= MAX_FRAMES) finish()
  }
  src.connect(node)
  node.connect(ctx.destination)       // required for onaudioprocess in some browsers; output is silent
  if (ctx.state === 'suspended') await ctx.resume()

  return {
    pause() { paused = true; if (speaking) { speaking = false; frames = [] } },
    resume() { paused = false },
    setGuarded(g) { guarded = g },
    get speaking() { return speaking },
    stop() {
      try { node.disconnect(); src.disconnect() } catch { /* already */ }
      stream.getTracks().forEach((t) => t.stop())
      ctx.close()
    },
  }
}
