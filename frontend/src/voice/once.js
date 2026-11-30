import { api, authHeaders } from '../api.js'
import { createRecorder } from './recorder.js'
import { BCP, browserText, pickVoice } from './voiceControl.js'

// One utterance in, one reply out, for the welcome screen (before anyone is signed in).

export function speakOnce(res, gnani) {
  return new Promise(async (resolve) => {
    const text = res.speak || res.say
    if (!text) return resolve()
    const bcp = res.tts_lang || BCP[res.lang] || 'hi-IN'
    if (gnani) {
      try {
        const r = await fetch('/api/voice/tts', { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ text, lang: res.lang }) })
        if (!r.ok) throw new Error('tts')
        const url = URL.createObjectURL(await r.blob())
        const a = new Audio(url)
        a.onended = () => { URL.revokeObjectURL(url); setTimeout(resolve, 200) }
        a.onerror = () => resolve()
        await a.play()
        return
      } catch { /* fall back to the browser voice */ }
    }
    if (!('speechSynthesis' in window)) return resolve()
    const synth = window.speechSynthesis
    synth.cancel()
    const u = new SpeechSynthesisUtterance(browserText(res, bcp))     // Devanagari for Hindi voices: far better pronunciation
    u.lang = bcp
    const v = pickVoice(bcp)
    if (v) u.voice = v
    // Chrome sometimes reports "ended" before it has even started speaking (after cancel()), which used to open the
    // microphone while Guru was still talking, so Guru's own question ended up in the transcript. Only finish once
    // the synthesiser is really silent, plus a short tail for the speaker's echo to die away.
    let finished = false
    const finish = () => {
      if (finished) return
      if (synth.speaking || synth.pending) { setTimeout(finish, 120); return }
      finished = true
      setTimeout(resolve, 250)
    }
    u.onend = finish
    u.onerror = finish
    setTimeout(() => synth.speak(u), 30)
    setTimeout(finish, 400 + text.length * 90)     // never hang if the browser drops the end event
  })
}

export function listenOnce(gnani, { lang = 'hi-IN', onLevel, timeoutMs = 12000 } = {}) {
  if (gnani) {
    return new Promise(async (resolve, reject) => {
      let rec
      const timer = setTimeout(() => { rec?.stop(); resolve({ text: '' }) }, timeoutMs)
      try {
        rec = await createRecorder({
          onLevel,
          onUtterance: async (blob) => {
            clearTimeout(timer)
            rec.stop()
            const form = new FormData()
            form.append('audio', blob, 'utterance.wav')
            form.append('role', 'signin')
            form.append('dual', '0')                 // names and roles, not numbers: one recognition pass is enough
            // the language the person is speaking, or let Prisma detect any Indian language
            form.append('languages', !lang || lang === 'auto' ? 'indic-auto' : lang === 'en-IN' ? 'en-IN,hi-IN' : `${lang},en-IN`)
            try { resolve(await api.upload('/api/voice/stt', form)) } catch (e) { reject(e) }
          },
        })
      } catch (e) { clearTimeout(timer); reject(e) }
    })
  }
  return new Promise((resolve, reject) => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) return reject(new Error('This browser has no speech recognition. Use Chrome or Edge.'))
    const rec = new SR()
    rec.lang = !lang || lang === 'auto' ? (navigator.language?.endsWith('-IN') ? navigator.language : 'hi-IN') : lang
    rec.maxAlternatives = 3
    rec.interimResults = false
    let done = false
    rec.onresult = (e) => { done = true; resolve({ text: e.results[0][0].transcript }) }
    rec.onerror = (e) => { if (!done) { done = true; e.error === 'no-speech' ? resolve({ text: '' }) : reject(new Error(e.error)) } }
    rec.onend = () => { if (!done) resolve({ text: '' }) }
    rec.start()
  })
}
