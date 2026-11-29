// Voice control of the whole screen, a more natural browser voice, and echo detection.
//
// domCommand(text): "click Publish", "upload dabao", "open Fractions homework", "type 3/4 in the answer box",
//   "scroll down", "go back": acts on whatever is visible, so every button and field is reachable by voice, including
//   ones no page registered explicitly. Returns {say} when it handled the utterance, else null.
// naturalSpeak(text, lang, rate, {onStart, onEnd, onBoundary}): picks the most natural installed voice for the language
//   (neural / "Natural" / Google voices first) and speaks sentence by sentence. That avoids Chrome cutting long
//   utterances off half-way, and gives natural pauses between sentences.
// isEcho(heard, said): true when what the microphone heard is mostly Guru's own words leaking from the speaker.

const VERB = /^\s*(please\s+)?(click|press|tap|hit|select|choose|open|kholo|khol do|dabao|daba do|dabaiye|chuno|start|show|dikhao)\b\s*(on\s+|the\s+)?/i
const TAIL = /\s*(button|par|pe|ko|wala|vala|please|karo|kar do|dabao|kholo|dikhao)\s*$/i
const CLICKABLE = 'button, a[href], [role="button"], [role="tab"], summary, label.check-row, .today-item, .hw-row, .lab-tool, .role-card, .nav'

function visible(el) {
  const r = el.getBoundingClientRect()
  return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden' && !el.disabled
}

function words(s) { return (s || '').toLowerCase().replace(/[^\p{L}\p{N}\s/]/gu, ' ').split(/\s+/).filter((w) => w.length > 1) }

function score(target, text) {
  const t = words(target), q = words(text)
  if (!t.length || !q.length) return 0
  const hit = q.filter((w) => t.some((x) => x === w || (w.length > 3 && (x.startsWith(w) || w.startsWith(x))))).length
  return hit / Math.max(q.length, Math.min(t.length, 4))
}

function bestMatch(els, text, labelOf) {
  let best = null, bestScore = 0
  for (const el of els) {
    const sc = score(labelOf(el), text)
    if (sc > bestScore) { best = el; bestScore = sc }
  }
  return bestScore >= 0.6 ? best : null
}

function setValue(el, value) {
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, 'value').set
  if (el.tagName === 'SELECT') {
    const opt = Array.from(el.options).find((o) => score(o.textContent, value) >= 0.6) || Array.from(el.options).find((o) => o.value === value)
    if (!opt) return false
    setter.call(el, opt.value)
    el.dispatchEvent(new Event('change', { bubbles: true }))
    return true
  }
  setter.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.dispatchEvent(new Event('change', { bubbles: true }))
  el.dispatchEvent(new Event('blur', { bubbles: true }))
  return true
}

function fieldLabel(el) {
  const id = el.id && document.querySelector(`label[for="${el.id}"]`)
  return [el.getAttribute('aria-label'), el.placeholder, el.name, id?.textContent, el.closest('label')?.textContent].filter(Boolean).join(' ')
}

export function domCommand(text) {
  const t = (text || '').trim()
  if (!t || t.split(/\s+/).length > 12) return null
  if (/^\s*(scroll|neeche|niche)\s*(down|neeche|jao|karo)?\s*$|^\s*scroll down/i.test(t)) { window.scrollBy({ top: 500, behavior: 'smooth' }); document.querySelector('.main')?.scrollBy({ top: 500, behavior: 'smooth' }); return { say: '' } }
  if (/^\s*(scroll up|upar (jao|scroll|karo)|upar)\s*$/i.test(t)) { window.scrollBy({ top: -500, behavior: 'smooth' }); document.querySelector('.main')?.scrollBy({ top: -500, behavior: 'smooth' }); return { say: '' } }
  if (/^\s*(go back|back|peeche jao|wapas jao)\s*$/i.test(t)) {
    const back = Array.from(document.querySelectorAll('button')).find((b) => visible(b) && /←|back|close|wapas/i.test(b.textContent))
    if (back) { back.click(); return { say: '' } }
  }
  // "type 3/4 in the answer box" / "answer box mein 3/4 likho"
  const typeEn = t.match(/^\s*(type|write|enter|fill)\s+(.+?)\s+(in|into)\s+(the\s+)?(.+)$/i)
  const typeHi = t.match(/^\s*(.+?)\s+(mein|me|में)\s+(.+?)\s+(likho|likh do|bharo|daalo|type karo)\s*$/i)
  if (typeEn || typeHi) {
    const value = typeEn ? typeEn[2] : typeHi[3]
    const field = typeEn ? typeEn[5] : typeHi[1]
    const els = Array.from(document.querySelectorAll('input:not([type=checkbox]):not([type=file]), textarea, select')).filter(visible)
    const el = bestMatch(els, field, fieldLabel) || (els.length === 1 ? els[0] : null)
    if (el && setValue(el, value)) { el.focus(); return { say: '' } }
  }
  // "click Publish" / "Publish dabao" / "open Fractions homework"
  const m = t.match(VERB)
  const tailHit = TAIL.test(t) && /(dabao|daba do|kholo|dikhao|par click)/i.test(t)
  if (!m && !tailHit) return null
  const label = t.replace(VERB, '').replace(TAIL, '').trim()
  if (!label) return null
  const els = Array.from(document.querySelectorAll(CLICKABLE)).filter(visible)
  const el = bestMatch(els, label, (e) => e.getAttribute('aria-label') || e.title || e.textContent)
  if (!el) return null
  if (el.matches('input[type=file]') || el.querySelector?.('input[type=file]')) return { say: 'Tap the highlighted box to choose the file; browsers need one tap for files.' }
  el.scrollIntoView({ block: 'center', behavior: 'smooth' })
  el.click()
  return { say: '' }
}

// ---- natural browser voice -------------------------------------------------------------------------------------

let voicesCache = []
if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
  const load = () => { voicesCache = window.speechSynthesis.getVoices() }
  load()
  window.speechSynthesis.onvoiceschanged = load
}

export function pickVoice(bcp47) {
  const lang = (bcp47 || 'en-IN').toLowerCase()
  const base = lang.split('-')[0]
  const cands = voicesCache.filter((v) => v.lang.toLowerCase() === lang || v.lang.toLowerCase().startsWith(base))
  const rank = (v) => (/(natural|neural|online|premium|enhanced)/i.test(v.name) ? 4 : 0) + (/google/i.test(v.name) ? 2 : 0) +
    (v.lang.toLowerCase() === lang ? 2 : 0) + (/(female|swara|kalpana|heera|neerja|aditi)/i.test(v.name) ? 1 : 0) + (v.localService ? 0 : 1)
  return cands.sort((a, b) => rank(b) - rank(a))[0] || null
}

export function sentences(text) {
  const parts = (text || '').match(/[^.!?।]+[.!?।]+["')\]]*|[^.!?।]+$/g) || [text]
  const out = []
  for (const p of parts.map((s) => s.trim()).filter(Boolean)) {
    if (out.length && (out[out.length - 1].length + p.length) < 90) out[out.length - 1] += ' ' + p   // keep short ones together
    else out.push(p)
  }
  return out
}

/** Speak text naturally; returns {stop()}. onBoundary(chars) reports how much has been spoken (for "continue"). */
export function naturalSpeak(text, bcp47, rate, { onStart, onEnd, onBoundary } = {}) {
  const synth = window.speechSynthesis
  if (!synth) { onEnd?.(); return { stop() {} } }
  synth.cancel()
  const chunks = sentences(text)
  const voice = pickVoice(bcp47)
  let i = 0, spoken = 0, stopped = false, started = false
  const next = () => {
    if (stopped) return
    if (i >= chunks.length) { onEnd?.(); return }
    const chunk = chunks[i++]
    const u = new SpeechSynthesisUtterance(chunk)
    u.lang = bcp47
    if (voice) u.voice = voice
    u.rate = Math.max(0.6, Math.min(1.6, 0.98 * (rate || 1)))
    u.pitch = 1.03
    u.onstart = () => { if (!started) { started = true; onStart?.() } }
    u.onboundary = (e) => onBoundary?.(spoken + (e.charIndex || 0))
    u.onend = () => { spoken += chunk.length + 1; onBoundary?.(spoken); setTimeout(next, 120) }    // a breath between sentences
    u.onerror = (e) => { if (e.error === 'interrupted' || e.error === 'canceled') return; next() }
    synth.speak(u)
  }
  setTimeout(next, 30)
  return { stop() { stopped = true; synth.cancel() } }
}

export function isEcho(heard, said) {
  const h = words(heard)
  if (!h.length || !said) return false
  const s = new Set(words(said))
  return h.filter((w) => s.has(w)).length / h.length >= 0.6
}
