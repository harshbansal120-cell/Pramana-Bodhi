import { api } from '../api.js'
import { createRecorder } from './recorder.js'

// One utterance in, one reply out, for the welcome screen (before anyone is signed in).

export function speakOnce(res, gnani) {
  return new Promise(async (resolve) => {
    const text = res.speak || res.say
    if (!text) return resolve()
    if (gnani) {
      try {
        const r = await fetch('/api/voice/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, lang: res.lang }) })
        if (!r.ok) throw new Error('tts')
        const url = URL.createObjectURL(await r.blob())
        const a = new Audio(url)
        a.onended = () => { URL.revokeObjectURL(url); resolve() }
        a.onerror = () => resolve()
        await a.play()
        return
      } catch { /* fall back to the browser voice */ }
    }
    if (!('speechSynthesis' in window)) return resolve()
    window.speechSynthesis.cancel()
    const u = new SpeechSynthesisUtterance(text)
    u.lang = res.lang === 'en' ? 'en-IN' : 'hi-IN'
    u.onend = resolve
    u.onerror = resolve
    window.speechSynthesis.speak(u)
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
            form.append('role', 'teacher')
            form.append('languages', 'hi-IN,en-IN')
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
    rec.lang = lang
    rec.interimResults = false
    let done = false
    rec.onresult = (e) => { done = true; resolve({ text: e.results[0][0].transcript }) }
    rec.onerror = (e) => { if (!done) { done = true; e.error === 'no-speech' ? resolve({ text: '' }) : reject(new Error(e.error)) } }
    rec.onend = () => { if (!done) resolve({ text: '' }) }
    rec.start()
  })
}
