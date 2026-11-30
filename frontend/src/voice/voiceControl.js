// Voice control of the whole screen, a more natural browser voice, and echo detection.
//
// domCommand(text): "click Publish", "upload dabao", "open Fractions homework", "type 3/4 in the answer box",
//   "scroll down", "go back": acts on whatever is visible, so every button and field is reachable by voice, including
//   ones no page registered explicitly. Returns {say} when it handled the utterance, else null.
// naturalSpeak(text, lang, rate, {onStart, onEnd, onBoundary}): picks the most natural installed voice for the language
//   (neural / "Natural" / Google voices first) and speaks sentence by sentence. That avoids Chrome cutting long
//   utterances off half-way, and gives natural pauses between sentences.
// isEcho(heard, ...said): true when what the microphone heard is mostly Guru's own words leaking from the speaker,
//   compared across scripts. shouldBargeIn(heard, ...said): only interrupt words or a real sentence cut Guru off.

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

// Buttons with consequences (sending, publishing, deleting): a voice "click" asks first and presses only after a yes,
// because speech recognition can mishear and these cannot be undone.
const HIGH_IMPACT = /publish|send|bhej|delete|remove|hata|mita|submit|approve|decline|reset|clear|wipe|tell the parent|sign out|unlink|भेज|हटा|मिटा/i
const YES = /^\s*(yes|yeah|yep|haan|haa|ha|ji haan|ji|ok(ay)?|sure|kar do|dabao|हाँ|हां|जी)\b/i
const NO = /^\s*(no|nope|nahi|nahin|mat|cancel|rehne do|ruko|नहीं|मत)\b/i
let pendingClick = null

export function domCommand(text) {
  const t = (text || '').trim()
  if (pendingClick && Date.now() - pendingClick.at < 30000) {
    const p = pendingClick
    if (YES.test(t)) { pendingClick = null; if (document.contains(p.el) && visible(p.el)) { p.el.click(); return { say: '' } } return { say: 'That button is no longer on the screen.' } }
    if (NO.test(t)) { pendingClick = null; return { say: 'Okay, not pressed.' } }
  }
  pendingClick = null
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
  const shown = (el.getAttribute('aria-label') || el.title || el.textContent || '').trim().slice(0, 60)
  if (HIGH_IMPACT.test(shown)) {
    pendingClick = { el, at: Date.now() }
    return { say: `Press "${shown}"? Say yes or no. ("${shown}" dabaun? Haan ya na.)` }
  }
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

// ---- echo vs. a real interruption ---------------------------------------------------------------------------------
// Guru often speaks Hinglish that the recogniser writes back in Devanagari (or the other way round), so words are
// compared by a script-free consonant skeleton: "samjhao" and "समझाओ" both become "smjh".

const DEVA = { 'क': 'k', 'ख': 'k', 'ग': 'g', 'घ': 'g', 'ङ': 'n', 'च': 'c', 'छ': 'c', 'ज': 'j', 'झ': 'j', 'ञ': 'n', 'ट': 't', 'ठ': 't',
  'ड': 'd', 'ढ': 'd', 'ण': 'n', 'त': 't', 'थ': 't', 'द': 'd', 'ध': 'd', 'न': 'n', 'प': 'p', 'फ': 'f', 'ब': 'b', 'भ': 'b', 'म': 'm',
  'य': 'y', 'र': 'r', 'ल': 'l', 'व': 'v', 'श': 's', 'ष': 's', 'स': 's', 'ह': 'h', 'ज़': 'j', 'फ़': 'f', 'ड़': 'd', 'ढ़': 'd', 'क़': 'k', 'ख़': 'k', 'ग़': 'g' }

function skel(word) {
  let w = (word || '').normalize('NFC').toLowerCase()
  if (/[\u0900-\u097F]/.test(w)) w = Array.from(w).map((ch) => DEVA[ch] || '').join('')
  else {
    w = w.replace(/ph/g, 'f').replace(/(kh|gh|ch|jh|th|dh|bh|sh)/g, (m) => m[0]).replace(/w/g, 'v').replace(/z/g, 'j').replace(/q/g, 'k')
      .replace(/x/g, 'ks').replace(/[aeiou]/g, '').replace(/(.)h$/, '$1')
  }
  return w.replace(/(.)\1+/g, '$1')
}

function skels(s) { return words(s).map(skel).filter((w) => w.length >= 1) }

/** True when what the microphone heard is mostly Guru's own words coming back from the speaker (any script). */
export function isEcho(heard, ...saids) {
  const h = skels(heard)
  const said = saids.filter(Boolean).join(' ')
  if (!h.length || !said) return false
  const s = new Set(skels(said))
  return h.filter((w) => s.has(w)).length / h.length >= 0.55
}

// Words that always mean "stop talking, I want to say something", in the languages Guru speaks.
const INTERRUPT = /\b(stop|wait|hold on|one (sec|second|minute)|sorry|excuse me|listen|no no|ruko|ruk(o|iye|ja)|ek (min|minute|second)|bas|suno|sunie|suniye|nahi nahi|thamba|thaamba|aagu|nillu|nillandi|nirthu|nil)\b|रुको|रुकिए|रुक जा|बस|सुनो|सुनिए|एक मिनट|नहीं नहीं|थांबा|থামো|শোনো|நில்லு|நிறுத்து|ఆగు|ఆపు|ನಿಲ್ಲು|നിർത്ത്|ઊભા રહો|રોકો|ਰੁਕੋ|ରୁହ/i

export function isInterrupt(heard) { return INTERRUPT.test(heard || '') }

/**
 * Should Guru stop talking because of what was heard while it was speaking? Yes for an explicit interrupt word, or for
 * a real sentence (4+ words) that is not Guru's own voice. Short sounds, "hmm", "ok" and echo never cut Guru off.
 */
export function shouldBargeIn(heard, ...saids) {
  if (!heard || !heard.trim()) return false
  if (isInterrupt(heard)) return true
  if (isEcho(heard, ...saids)) return false
  return words(heard).length >= 4
}

// BCP-47 tags for every language Guru speaks (server language codes -> speech engines)
export const BCP = { en: 'en-IN', hinglish: 'hi-IN', hi: 'hi-IN', mr: 'mr-IN', bn: 'bn-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN',
  ml: 'ml-IN', gu: 'gu-IN', pa: 'pa-IN', or: 'or-IN' }

/** What to hand the browser's voice: a Hindi voice reads Devanagari far better than Roman Hinglish. */
export function browserText(res, bcp) {
  if ((bcp || '').startsWith('hi') && res?.speak_deva) return res.speak_deva
  return res?.speak || res?.say || ''
}
