import { useCallback, useEffect, useRef, useState } from 'react'
import { api, authHeaders } from '../api.js'
import { createRecorder } from './recorder.js'
import { openLive } from './geminiLive.js'
import { openSTT, streamTTS } from './gnaniStream.js'
import { BCP, browserText, domCommand, isEcho, naturalSpeak, shouldBargeIn } from './voiceControl.js'
import { isDemo } from '../demo/state.js'
import { demoAudio } from '../demo/audio.js'
import { demoScenario, loadDemoData } from '../demo/router.js'

// The voice agent, shared by every page: one conversation per signed-in user (student, teacher or parent).
//
// Provider : Gnani (Prisma STT + Timbre TTS) is primary; if Gnani fails mid-conversation the conversation moves to
//            Gemini Live by itself (when the server has a Gemini key), else the browser voice.
// Speech in : Gnani Prisma v3.0 through /api/voice/stt (utterances cut by our VAD, with acoustic features of how
//             it was said), or the browser's speech recognition when no Gnani key is configured; then our recorder
//             runs alongside only to measure how the student sounds (/api/voice/features).
// Brain     : /api/agent/turn decides what was meant (no fixed phrases) and returns what to say, plus optional
//             `navigate`, `data`, a teacher voice persona to speak in, and the listener's preferred speed.
// Speech out: Gnani Timbre v3.0, or a teacher's own cloned voice, through /api/voice/tts; else the browser.
// Capture   : when the agent asks a teacher to read a line for their voice recording, the next utterance goes
//             to /api/agent/take instead of the brain, and the loop continues by voice until the voice is made.
// Hands-free: after replying it listens again; speaking over it interrupts (barge-in).

const BROWSER_LANG = BCP
const TTS_LANG = BCP
// Gnani Prisma language hints: the person's language first, English second (Indian speech mixes them freely)
const sttLanguages = (code) => (!code || code === 'en' ? 'en-IN,hi-IN' : `${BCP[code] || 'hi-IN'},en-IN`)

// Latency is reported to the server (/api/voice/metrics, shown in Evaluation) against the product targets.
function metric(provider, kind, ms) {
  if (!(ms >= 0) || ms > 60000 || isDemo()) return
  fetch('/api/voice/metrics', { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify({ provider, kind, ms: Math.round(ms) }) }).catch(() => {})
}

const spokenRef0 = { chars: 0 }     // browser speech: characters spoken so far (from boundary events)

let currentBrowserSpeech = null
function browserSpeak(text, lang, speed, onEnd, onStart) {
  if (!('speechSynthesis' in window)) { onEnd && onEnd(); return }
  spokenRef0.chars = 0
  currentBrowserSpeech?.stop()
  const bcp = /^[a-z]{2}-IN$/.test(lang || '') ? lang : (TTS_LANG[lang] || 'hi-IN')
  currentBrowserSpeech = naturalSpeak(text, bcp, speed, { onStart, onEnd, onBoundary: (n) => { spokenRef0.chars = n } })
}

export function useVoiceAgent({ role, user, view, childId, onNavigate, onData, initialTurns }) {
  const [status, setStatus] = useState(null)            // {brain, gnani}
  const [turns, setTurns] = useState([])
  const [state, setState] = useState('idle')            // idle | listening | hearing | thinking | speaking
  const [live, setLive] = useState(false)               // hands-free conversation on
  const [voiceOut, setVoiceOut] = useState(true)
  const [caption, setCaption] = useState('')
  const [error, setError] = useState('')
  const [level, setLevel] = useState(0)
  const [browserLang, setBrowserLang] = useState(BROWSER_LANG[user?.language] || 'en-IN')
  const [speechLang, setSpeechLangState] = useState(user?.language || 'hinglish')   // the conversation's language (any Gnani language)
  const [capture, setCaptureState] = useState(null)     // {kind:'voice_take', persona_id, line, lines}
  const [voice, setVoice] = useState(null)              // persona speaking right now ({label, teacher, cloned})
  const [speed, setSpeed] = useState(1)

  const recRef = useRef(null)          // our recorder (Gnani path, capture, and feature measurement)
  const srRef = useRef(null)           // browser path: SpeechRecognition
  const audioRef = useRef(null)
  const liveRef = useRef(false)
  const busyRef = useRef(false)
  const lastSayRef = useRef('')
  const captureRef = useRef(null)
  const lastBlobRef = useRef(null)     // browser path: latest utterance audio, for features
  const speechStartRef = useRef(0)
  const ctxRef = useRef({})
  ctxRef.current = { role, user, view, childId, onNavigate, onData, voiceOut, browserLang, speed, gnaniStreaming: !!status?.gnani?.streaming }

  const localRef = useRef(null)          // a page's own voice commands ("explain the third paragraph"), checked first
  const seqRef = useRef(0)               // every new utterance supersedes any reply still on its way
  const actionsRef = useRef(new Map())   // screen actions registered by the visible page: id -> {id, label, keywords, run}
  const pageRef = useRef(null)           // what is open on the screen (sent to the brain as context)
  const globalsRef = useRef([])          // app-wide voice handlers (e.g. "ab Kabir ki baari" on a shared device)
  const sttRef = useRef(null)            // Gnani streaming STT socket, if open
  const gateRef = useRef([])             // frames held back while Guru talks (pre-roll for a real interruption)
  const streamFailRef = useRef(false)    // Gnani streaming failed once: use the REST endpoints
  const playRef = useRef(null)           // Gnani streaming TTS playback
  const speakingSayRef = useRef('')      // the reply being spoken (for "continue" after an interruption)
  const endOfSpeechRef = useRef(0)       // when the user stopped speaking (latency)
  const speakingAllRef = useRef([])      // every written form of that reply (Roman, spoken, Devanagari): echo checks
  const pendingRef = useRef(null)        // something short said over Guru: answered once Guru finishes the sentence
  const spokeEndRef = useRef(0)          // when Guru last stopped talking (the speaker's echo tail)
  const langRef = useRef(null)           // the language of the conversation right now (follows the person)
  const liveRef2 = useRef(null)          // the open Gemini Live session, if any
  const liveFailedRef = useRef(false)    // Live failed once this page load: use the fallback stack
  const fromLiveRef = useRef(false)      // the reply being handled will be spoken by Live itself (tool result)
  const [provider, setProvider] = useState('browser')
  const gnaniFailedRef = useRef(false)   // Gnani failed this page load: Gemini Live (the fallback) takes over
  const [, setFellBack] = useState(0)
  const useLive = (status?.voice === 'live' || (gnaniFailedRef.current && !!status?.live?.available)) && !liveFailedRef.current
  const gnani = useLive ? false : !gnaniFailedRef.current && !!(status?.gnani?.ready || (status?.voice === 'live' && status?.gnani?.configured))
  const gnaniRef = useRef(false)
  gnaniRef.current = gnani
  const useLiveRef = useRef(false)
  useLiveRef.current = useLive && view !== 'speaking'      // speaking practice needs our recorder's acoustic features

  const setCapture = (c) => { captureRef.current = c || null; setCaptureState(c || null) }

  useEffect(() => { api.get('/api/agent/status').then(setStatus).catch(() => setStatus({ brain: {}, gnani: {} })) }, [])
  // a page dictating into a text box (Tutor, Mind Lab narration) takes the microphone: stop the hands-free session first
  useEffect(() => {
    const onClaim = () => { if (liveRef.current) stopAll() }
    window.addEventListener('pramana:mic-claim', onClaim)
    return () => window.removeEventListener('pramana:mic-claim', onClaim)
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  const [brainHealth, setBrainHealth] = useState(null)   // is speech understood by the AI model or by basic rules?
  useEffect(() => { api.get('/api/agent/brain-health').then(setBrainHealth).catch(() => setBrainHealth(null)) }, [])

  // a new user starts a new conversation; after signing in by voice, the conversation starts by itself
  useEffect(() => {
    if (!user) return
    stopAll()
    setTurns(initialTurns || [])
    setError('')
    setCapture(null)
    api.get(`/api/agent/greet?role=${role}&user_id=${user.id}`).then((g) => {
      lastSayRef.current = g.say
      if (g.speed) setSpeed(g.speed)
      setTurns((t) => (t.length ? t : [{ who: 'agent', text: g.say, res: g }]))
      let auto = false
      try { auto = sessionStorage.getItem('pramana.autolive') === '1'; sessionStorage.removeItem('pramana.autolive') } catch { /* storage */ }
      if (auto) { startRef.current?.().then(() => speakRef.current?.(g)) }
    }).catch(() => {})
    return stopAll
  }, [role, user?.id])  // eslint-disable-line react-hooks/exhaustive-deps

  const reportInterrupted = (spokenChars) => {
    const c = ctxRef.current
    const say = speakingSayRef.current
    if (!c.user || !say || spokenChars >= say.length - 3) return
    api.post('/api/agent/interrupted', { role: c.role, user_id: c.user.id, say, spoken_chars: Math.max(0, Math.round(spokenChars)) }).catch(() => {})
  }

  const stopSpeaking = useCallback((bargeIn = false) => {
    const say = speakingSayRef.current
    if (bargeIn === true && say) {
      let frac = null
      if (audioRef.current?.duration) frac = audioRef.current.currentTime / audioRef.current.duration
      else if (playRef.current?.total()) frac = playRef.current.elapsed() / playRef.current.total()
      if (frac != null) reportInterrupted(frac * say.length)
      else if (window.speechSynthesis?.speaking) reportInterrupted(spokenRef0.chars)
    }
    if (playRef.current) { playRef.current.stop(); playRef.current = null }
    if (isDemo()) demoAudio.stop()
    currentBrowserSpeech?.stop(); currentBrowserSpeech = null
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null }
    liveRef2.current?.interrupt()
    window.speechSynthesis?.cancel()
    recRef.current?.setGuarded(false)
  }, [])

  function stopAll() {
    sttRef.current?.close()
    sttRef.current = null
    liveRef2.current?.close()
    liveRef2.current = null
    liveRef.current = false
    setLive(false)
    stopSpeaking()
    try { srRef.current?.abort() } catch { /* idle */ }
    recRef.current?.stop()
    recRef.current = null
    setState('idle')
  }

  const afterSpeech = () => {
    recRef.current?.setGuarded(false)
    spokeEndRef.current = performance.now()
    const pending = pendingRef.current
    pendingRef.current = null
    if (pending) { setTimeout(() => sendRef.current?.(pending.text, pending.opts || {}), 50); return }
    if (liveRef2.current?.open) return          // Live listens continuously by itself
    if (!liveRef.current) { setState('idle'); return }
    setState('listening')
    if (!gnaniRef.current && !captureRef.current) startBrowserListening()
  }

  const speak = useCallback(async (res) => {
    if (res?.voice !== undefined) setVoice(res.voice || null)
    if (res?.speed) setSpeed(res.speed)
    if (!ctxRef.current.voiceOut || !res?.say) { afterSpeech(); return }
    setCaption(res.say)
    if (isDemo()) {                             // Demo Mode: the reply's prerecorded clip, never a speech service
      setState('speaking')
      speakingSayRef.current = res.say
      const r = res.demo_audio ? await demoAudio.play(res.demo_audio) : 'none'
      if (r !== 'stopped') afterSpeech()
      return
    }
    if (liveRef2.current?.open) {                // Gemini Live speaks; it reports speaking/listening itself
      if (fromLiveRef.current) { fromLiveRef.current = false; return }   // already the tool result being spoken
      liveRef2.current.say(res.speak || res.say)
      return
    }
    setState('speaking')
    speakingSayRef.current = res.say
    speakingAllRef.current = [res.say, res.speak, res.speak_deva]
    const sp = res.speed || ctxRef.current.speed || 1
    const t0 = endOfSpeechRef.current
    const firstAudio = (prov) => { if (t0) { metric(prov, 'first_audio', performance.now() - t0); endOfSpeechRef.current = 0 } }
    if (gnaniRef.current && ctxRef.current.gnaniStreaming && !streamFailRef.current && !res.persona_id) {
      const ts = performance.now()
      try {
        recRef.current?.setGuarded(true)
        const pl = await streamTTS({ text: res.speak || res.say, lang: res.lang, style: res.tts_style, speed: sp },
          { onFirstAudio: () => { metric('gnani-stream', 'tts_first_chunk', performance.now() - ts); firstAudio('gnani-stream') } })
        playRef.current = pl
        pl.done.then(() => { if (playRef.current === pl) { playRef.current = null; afterSpeech() } })
        return
      } catch (e) {
        streamFailRef.current = true                // keep using REST for this page load
      }
    }
    if (gnaniRef.current) {
      try {
        const r = await fetch('/api/voice/tts', {
          method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ text: res.speak || res.say, lang: res.lang, style: res.tts_style, persona_id: res.persona_id || null, speed: sp }),
        })
        if (!r.ok) throw new Error(await r.text())
        const url = URL.createObjectURL(await r.blob())
        const audio = new Audio(url)
        audioRef.current = audio
        recRef.current?.setGuarded(true)          // keep listening for barge-in, but ignore our own voice
        audio.onended = () => { URL.revokeObjectURL(url); if (audioRef.current === audio) { audioRef.current = null; afterSpeech() } }
        await audio.play()
        firstAudio('gnani')
        return
      } catch (e) {
        if (fallToLiveRef.current?.(`Gnani voice: ${String(e.message || e).slice(0, 80)}`, res.speak || res.say)) return
        setError(`Gnani voice unavailable, using the browser voice. ${String(e.message || e).slice(0, 120)}`)
      }
    }
    if (captureRef.current) recRef.current?.pause()     // never record our own voice reading the line
    const bcp = res.tts_lang || TTS_LANG[res.lang] || 'hi-IN'
    browserSpeak(browserText(res, bcp), bcp, sp, () => { if (captureRef.current) recRef.current?.resume(); afterSpeech() },
      () => firstAudio('browser'))
    if (liveRef.current && !gnaniRef.current && !captureRef.current) setTimeout(() => startBrowserListening(), 350)   // barge-in
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  const speakRef = useRef(null)
  speakRef.current = speak

  const runAction = (ua) => {
    const a = ua && actionsRef.current.get(ua.id)
    if (!a) return
    try { a.run(ua.args || '') } catch (e) { setError(`Could not do that: ${e.message}`) }
  }

  const handleRes = useCallback((res) => {
    const c = ctxRef.current
    if (res.lang && BCP[res.lang]) {
      langRef.current = res.lang
      setSpeechLangState(res.lang)
      if (BCP[res.lang] !== c.browserLang) { c.browserLang = BCP[res.lang]; setBrowserLang(BCP[res.lang]) }
    }
    if (res.data?.accessibility?.read_aloud) { setVoiceOut(true); c.voiceOut = true }   // "mujhe padhna nahi aata": everything is spoken
    if (res.ui_action) runAction(res.ui_action)
    lastSayRef.current = res.say
    setTurns((t) => [...t, { who: 'agent', text: res.say, res }])
    const cap = res.capture !== undefined ? res.capture : res.data?.capture
    if (cap !== undefined) setCapture(cap)
    if (res.navigate && c.onNavigate) c.onNavigate(res.navigate, res)
    if (res.data && c.onData) c.onData(res.data, res)
    speak(res)
  }, [speak])

  const screenActions = () => Array.from(actionsRef.current.values()).map(({ id, label, keywords }) => ({ id, label, keywords: keywords || [] }))

  // the page's own commands first, then any visible button or field ("click Publish"), then the brain
  const resolve = async (text, extra) => {
    const c = ctxRef.current
    const lang = c.user.language === 'en' ? 'en' : 'hinglish'
    const local = localRef.current?.(text)
    if (local) return { lang, ...(await local) }
    for (const g of globalsRef.current) {
      const r = g(text)
      if (r) return { lang, ...(await r) }
    }
    const dom = domCommand(text)
    if (dom) return { lang, say: dom.say || (lang === 'en' ? 'Done.' : 'Ho gaya.'), dom: true }
    if (!navigator.onLine) {
      return { lang, say: lang === 'en'
        ? "I'm offline right now. Downloaded lessons still work: open Modes, then Offline, and say next, hint, repeat, or your answer. Everything syncs when the internet is back."
        : 'Abhi internet nahi hai. Download kiye hue lessons chalte rahenge: Modes mein Offline kholiye, aur next, hint, repeat ya apna jawab boliye. Internet aate hi sab sync ho jaayega.' }
    }
    return api.post('/api/agent/turn', { role: c.role, user_id: c.user.id, text, view: c.view, child_id: c.childId,
      screen_actions: screenActions(), page: pageRef.current, ...extra })
  }

  const send = useCallback(async (text, { alternatives = null, detected = null, features = null } = {}) => {
    const c = ctxRef.current
    if (!text?.trim() || !c.user) return
    const seq = ++seqRef.current                     // a newer utterance always wins over an older one still in flight
    stopSpeaking()
    busyRef.current = true
    setError('')
    setCaption(text)
    setState('thinking')
    setTurns((t) => [...t, { who: 'user', text }])
    try {
      const res = await resolve(text, { alternatives, detected_language: detected, features })
      if (seq !== seqRef.current) return             // superseded: drop it silently
      busyRef.current = false
      handleRes(res)
    } catch (e) {
      if (seq !== seqRef.current) return
      busyRef.current = false
      setError(e.message)
      setState(liveRef.current ? 'listening' : 'idle')
    }
  }, [handleRes])  // eslint-disable-line react-hooks/exhaustive-deps
  const sendRef = useRef(null)
  sendRef.current = send

  const guruTalking = () => !!(audioRef.current || playRef.current || window.speechSynthesis?.speaking)
  // Something was heard while Guru talks (or just after): cut Guru off, ignore it as echo, or keep it for afterwards.
  // Returns true when the caller should send it now.
  const overGuru = (text, opts) => {
    const said = speakingAllRef.current
    // just after Guru stops, only a long run of Guru's own words is echo: a short answer to its question is real
    if (!guruTalking()) return !(performance.now() - spokeEndRef.current < 1500 && text.trim().split(/\s+/).length >= 3 && isEcho(text, ...said))
    if (shouldBargeIn(text, ...said)) { stopSpeaking(true); return true }
    if (isEcho(text, ...said)) return false
    pendingRef.current = { text, opts }         // a short "haan" / "teen" over Guru: answered when the sentence ends
    return false
  }

  // ---- Gemini Live: one utterance heard by Live -> Pramana's brain -> text for Live to speak
  const liveTurn = useCallback(async (text, transcript) => {
    const c = ctxRef.current
    if (!text?.trim() || !c.user) return ''
    setCaption(text)
    setTurns((t) => [...t, { who: 'user', text }])
    try {
      const alts = transcript && transcript !== text ? [transcript] : null
      const seq = ++seqRef.current
      const res = await resolve(text, { alternatives: alts })
      if (seq !== seqRef.current) return ''          // the person already said something newer
      fromLiveRef.current = true
      speakingSayRef.current = res.say || ''
      handleRes(res)
      fromLiveRef.current = false
      return c.voiceOut ? (res.speak || res.say || '') : ''
    } catch (e) {
      setError(e.message)
      return ''
    }
  }, [handleRes])

  const startLive = useCallback(async () => {
    try {
      const sess = await openLive({
        purpose: 'agent',
        onUtterance: liveTurn,
        onUserCaption: (t) => setCaption(t),
        onState: (st) => { if (liveRef.current) setState(st) },
        onLevel: (rms) => setLevel(rms),
        onMetric: (kind, ms) => metric('live', kind, ms),
        onInterrupted: (spokenText) => reportInterrupted((spokenText || '').length),
        onClose: (why) => {
          if (liveRef2.current !== sess) return
          liveRef2.current = null
          // sessions end after a while (or on a network blip): reconnect quietly while the conversation is on
          if (liveRef.current && !captureRef.current) startLive().then((ok) => { if (!ok) setError(`Gemini Live ended (${why}).`) })
        },
      })
      liveRef2.current = sess
      setProvider('live')
      return true
    } catch (e) {
      liveFailedRef.current = true
      setError(`Gemini Live unavailable (${String(e.message || e).slice(0, 100)}); using ${status?.gnani?.configured ? 'Gnani' : 'the browser voice'}.`)
      return false
    }
  }, [liveTurn, status])  // eslint-disable-line react-hooks/exhaustive-deps

  // ---- a line of a teacher's voice recording
  const sendTake = useCallback(async (blob) => {
    const c = ctxRef.current
    const cap = captureRef.current
    busyRef.current = true
    setState('thinking')
    setCaption(`Saving line ${cap.line + 1} of ${cap.lines.length}…`)
    setTurns((t) => [...t, { who: 'user', text: `🎙 ${cap.lines[cap.line]}` }])
    const form = new FormData()
    form.append('audio', blob, 'take.wav')
    form.append('teacher_id', c.user.id)
    form.append('persona_id', cap.persona_id)
    form.append('line', String(cap.line))
    try {
      const res = await api.upload('/api/agent/take', form)
      busyRef.current = false
      handleRes(res)
    } catch (e) {
      busyRef.current = false
      setError(`Recording: ${e.message}`)
      setState(liveRef.current ? 'listening' : 'idle')
    }
  }, [handleRes])

  // ---- Gnani path: VAD utterances -> Prisma (or a capture take)
  const onUtterance = useCallback(async (blob) => {
    const c = ctxRef.current
    if (captureRef.current) { if (!busyRef.current) sendTake(blob); return }
    if (!gnaniRef.current) { lastBlobRef.current = { blob, t: Date.now() }; return }   // browser path: just for features
    if (sttRef.current?.open) return                    // streaming STT already has this speech
    endOfSpeechRef.current = performance.now()
    if (!guruTalking()) { setState('thinking'); setCaption('…') }
    const form = new FormData()
    form.append('audio', blob, 'utterance.wav')
    form.append('role', c.role)
    form.append('user_id', c.user?.id || '')
    form.append('previous_text', lastSayRef.current || '')
    form.append('languages', sttLanguages(langRef.current || c.user?.language))
    try {
      const r = await api.upload('/api/voice/stt', form)
      if (!r.text?.trim()) { setCaption(''); setState(guruTalking() ? 'speaking' : liveRef.current ? 'listening' : 'idle'); return }   // noise, ignore
      const opts = { alternatives: r.alternatives, detected: r.language, features: r.features }
      if (!overGuru(r.text, opts)) { if (guruTalking()) setState('speaking'); return }
      await send(r.text, opts)
    } catch (e) {
      if (fallToLiveRef.current?.(`Gnani speech recognition: ${String(e.message || e).slice(0, 80)}`)) return
      setError(`Speech recognition: ${e.message}`)
      setState(liveRef.current ? 'listening' : 'idle')
    }
  }, [send, sendTake])

  const ensureRecorder = useCallback(async () => {
    if (recRef.current) return recRef.current
    recRef.current = await createRecorder({
      onUtterance,
      onFrame: (f) => {
        if (!sttRef.current?.open) return
        // while Guru talks, only real speech (the guarded VAD open) reaches the recogniser; otherwise silence, so the
        // speaker's echo is never transcribed. The last few frames are kept so the first syllable is not clipped.
        if (guruTalking() && !recRef.current?.speaking) {
          gateRef.current.push(f); if (gateRef.current.length > 4) gateRef.current.shift()
          sttRef.current.send(new Float32Array(f.length))
          return
        }
        if (gateRef.current.length) { gateRef.current.forEach((g) => sttRef.current.send(g)); gateRef.current = [] }
        sttRef.current.send(f)
      },
      onSpeechStart: () => {
        speechStartRef.current = Date.now()
        if (captureRef.current) { if (audioRef.current || playRef.current) stopSpeaking(true); setState('hearing'); setCaption(''); return }
        if (gnaniRef.current && !guruTalking()) { setState('hearing'); setCaption('') }   // over Guru: decided on the words
      },
      onLevel: (rms) => setLevel(rms),
    })
    return recRef.current
  }, [onUtterance, stopSpeaking])

  // browser path: wait briefly for our recorder's copy of the same utterance, then measure it
  const browserFeatures = async (since) => {
    for (let i = 0; i < 12; i++) {
      const b = lastBlobRef.current
      if (b && b.t >= since) {
        try {
          const form = new FormData()
          form.append('audio', b.blob, 'utterance.wav')
          return (await api.upload('/api/voice/features', form)).features
        } catch { return null }
      }
      await new Promise((r) => setTimeout(r, 100))
    }
    return null
  }

  // ---- browser path
  const startBrowserListening = useCallback(() => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) { setError('This browser has no speech recognition. Use Chrome or Edge, or type.'); return }
    try { srRef.current?.abort() } catch { /* idle */ }
    const rec = new SR()
    rec.lang = ctxRef.current.browserLang
    rec.interimResults = true
    rec.maxAlternatives = 3
    if (!navigator.onLine && 'processLocally' in rec) rec.processLocally = true     // on-device recognition where the browser has it
    let started = Date.now()
    rec.onspeechstart = () => { started = Date.now() - 400; if (!guruTalking()) setState('hearing') }
    rec.onresult = async (e) => {
      const res = e.results[e.results.length - 1]
      const heard = res[0].transcript
      const said = speakingAllRef.current
      const echo = (guruTalking() || (performance.now() - spokeEndRef.current < 1500 && heard.trim().split(/\s+/).length >= 3)) && isEcho(heard, ...said)
      if (!res.isFinal) {
        // interrupt Guru only for "ruko / stop / wait" or a real sentence that is not Guru's own voice from the speaker
        if (guruTalking()) { if (shouldBargeIn(heard, ...said)) { stopSpeaking(true); setState('hearing'); setCaption(heard) } }
        else if (!echo) { setState('hearing'); setCaption(heard) }
        return
      }
      if (echo) return
      const alts = Array.from(res).slice(1).map((a) => a.transcript)
      const text = heard
      if (!overGuru(text, { alternatives: alts })) return
      endOfSpeechRef.current = performance.now()
      const features = recRef.current ? await browserFeatures(started) : null
      send(text, { alternatives: alts, features })
    }
    rec.onerror = (e) => { if (!['no-speech', 'aborted'].includes(e.error)) setError(`Microphone: ${e.error}`) }
    rec.onend = () => {
      if (liveRef.current && !captureRef.current && srRef.current === rec) {
        try { rec.start() } catch { /* restarting too fast */ }
      }
    }
    srRef.current = rec
    try { rec.start(); setState('listening') } catch { /* already started */ }
  }, [send, stopSpeaking])  // eslint-disable-line react-hooks/exhaustive-deps

  // Demo Mode: tapping the microphone "says" the next scripted line. Its recorded clip plays while the caption
  // fills in (the simulated transcript), then it goes through the same send() path as real speech.
  const demoTalk = useCallback(async () => {
    await loadDemoData()
    const c = ctxRef.current
    const line = demoScenario()?.next(c.role)
    if (!line || !c.user) return null
    stopSpeaking()
    setError('')
    setState('hearing')
    setCaption('')
    const r = await demoAudio.play(line.clip, { onProgress: (f) => setCaption(line.text.slice(0, Math.max(1, Math.ceil(line.text.length * f)))) })
    if (r === 'stopped') { setState('idle'); setCaption(''); return null }
    await sendRef.current?.(line.text)
    return line
  }, [stopSpeaking])

  const start = useCallback(async () => {
    setError('')
    if (isDemo()) { demoTalk(); return }
    liveRef.current = true
    setLive(true)
    if (useLiveRef.current && !captureRef.current) {
      setState('thinking')
      if (await startLive()) return
      gnaniRef.current = !!status?.gnani?.configured        // fall back right away, without waiting for a re-render
    }
    setProvider(gnaniRef.current ? 'gnani' : 'browser')
    try {
      const rec = await ensureRecorder()
      rec.resume()
    } catch (e) {
      if (gnaniRef.current) {
        setError(`Microphone: ${e.message}`)
        liveRef.current = false; setLive(false)
        return
      }
    }
    if (gnaniRef.current && ctxRef.current.gnaniStreaming && !streamFailRef.current && !sttRef.current) {
      const c = ctxRef.current
      try {
        sttRef.current = await openSTT({
          role: c.role, userId: c.user?.id, languages: sttLanguages(langRef.current || c.user?.language), previousText: lastSayRef.current,
          onSpeechStart: () => { if (!guruTalking()) setState('hearing') },     // over Guru: decided on the words
          onTranscript: (text) => {
            if (captureRef.current) return
            if (!overGuru(text, {})) return             // echo, or kept until Guru finishes
            endOfSpeechRef.current = performance.now()
            send(text)
          },
          onClose: () => { sttRef.current = null },
        })
      } catch (e) {
        streamFailRef.current = true
        sttRef.current = null
      }
    }
    if (gnaniRef.current || captureRef.current) setState('listening')
    else startBrowserListening()
  }, [ensureRecorder, startBrowserListening, startLive, status, demoTalk])
  const startRef = useRef(null)
  startRef.current = start

  // Gnani failed (key rejected, network, quota): continue the same conversation on Gemini Live, the fallback stack
  const fallToLiveRef = useRef(null)
  fallToLiveRef.current = (why, thenSay) => {
    if (gnaniFailedRef.current || !status?.live?.available || liveFailedRef.current || captureRef.current || !liveRef.current) return false
    gnaniFailedRef.current = true
    gnaniRef.current = false
    sttRef.current?.close(); sttRef.current = null
    recRef.current?.stop(); recRef.current = null
    setError(`${why}. Switched to Gemini Live.`)
    setFellBack((n) => n + 1)
    startLive().then((ok) => {
      if (ok) { if (thenSay) liveRef2.current?.say(thenSay) } else { setProvider('browser'); startBrowserListening() }
    })
    return true
  }

  // while a recording line is awaited the browser recogniser must not take the microphone's words
  useEffect(() => {
    if (capture) {
      liveRef2.current?.close(); liveRef2.current = null           // a recording line must not go to Live
      try { srRef.current?.abort() } catch { /* idle */ }
      if (liveRef.current) ensureRecorder().catch(() => {})
    }
  }, [capture, ensureRecorder])

  // the person picks the language to be heard in (the dock): Gnani's language hints and the browser recogniser follow
  const setSpeechLang = useCallback((code) => {
    if (!BCP[code]) return
    langRef.current = code
    setSpeechLangState(code)
    ctxRef.current.browserLang = BCP[code]
    setBrowserLang(BCP[code])
    const c = ctxRef.current
    if (c.user) api.patch(`/api/agent/users/${c.role}/${c.user.id}`, { language: code }).catch(() => {})   // Guru replies in it from now on
    if (liveRef.current && !gnaniRef.current && !liveRef2.current?.open && !captureRef.current) startBrowserListening()
    if (sttRef.current) { sttRef.current.close(); sttRef.current = null; if (liveRef.current) startRef.current?.() }   // reopen with new hints
  }, [startBrowserListening])

  const toggle = useCallback(() => { if (liveRef.current) stopAll(); else start() }, [start])  // eslint-disable-line react-hooks/exhaustive-deps
  const replay = useCallback((res) => speak(res), [speak])
  const cancelCapture = useCallback(() => { setCapture(null); if (liveRef.current) afterSpeech() }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  return {
    status, brainHealth, gnani, provider, turns, setTurns, state, live, caption, error, level, voiceOut, setVoiceOut,
    browserLang, setBrowserLang, speechLang, setSpeechLang, send, start, stop: stopAll, toggle, stopSpeaking, replay, speak,
    capture, cancelCapture, voice, speed, demoTalk,
    setLocalHandler: (fn) => { localRef.current = fn },
    // a page registers what can be done on it by voice: [{id, label, keywords, run(args)}]; returns an unregister fn
    registerActions: (list) => {
      list.forEach((a) => actionsRef.current.set(a.id, a))
      return () => list.forEach((a) => { if (actionsRef.current.get(a.id) === a) actionsRef.current.delete(a.id) })
    },
    setPageContext: (ctx) => { pageRef.current = ctx },
    registerGlobalHandler: (fn) => { globalsRef.current.push(fn); return () => { globalsRef.current = globalsRef.current.filter((x) => x !== fn) } },
  }
}
