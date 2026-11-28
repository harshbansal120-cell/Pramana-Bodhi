import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'

// Pramana Guru: the student's voice-first Socratic lesson.
// Voice in: the browser's speech recognition (Chrome / Edge), en-IN or hi-IN, with confidence and
// alternatives sent to the server so it can tell a misheard number from a wrong one.
// Voice out: speech synthesis. Speaking while Guru talks interrupts it (barge-in).

const STARTERS = [
  ['Guruji, mujhe fractions samjhao', 'Fractions'],
  ['Teach me percentages', 'Percentages'],
  ['Mujhe equations sikhao', 'Linear equations'],
  ['Teach me profit and loss', 'Profit and loss'],
  ['Teach me dividing fractions', 'Dividing fractions'],
]
const CHIPS = [
  ['Repeat', 'repeat'], ['Simpler please', 'simpler'], ['Hint', 'hint'], ['Why?', 'why'],
  ['Cricket example', 'explain this using a cricket example'], ['Market example', 'explain with a sabzi market example'],
  ['Kitchen example', 'explain with a roti example'], ["I don't know", "I don't know"],
]
const MOVE_LABEL = {
  advance: 'Correct: moving on', probe: 'Testing a hypothesis', remediate: 'Teaching the fix',
  recheck_arithmetic: 'Looks like a slip', confirm_number: 'Checking what was heard', ask_reasoning: 'Asking for reasoning',
  scaffold: 'Giving a hint', ask_repeat: 'Audio unclear', show_solution: 'Showing the solution', revisit: 'Revisiting a prerequisite',
}
const EVIDENCE_LABEL = {
  correct: 'Correct answer', misconception: 'Matches a buggy rule', slip: 'Arithmetic slip', speech: 'Possible mishearing',
  unclear_audio: 'Low recognition confidence', dont_know: "Said they don't know", no_number: 'No number heard', unexplained: 'Wrong, unexplained',
}

function speakText(text, lang, onEnd) {
  if (!('speechSynthesis' in window)) { onEnd && onEnd(); return }
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text.replace(/×/g, ' times ').replace(/÷/g, ' divided by ').replace(/₹/g, 'rupees '))
  u.lang = lang === 'en' ? 'en-IN' : 'hi-IN'
  u.rate = 0.95
  u.onend = () => onEnd && onEnd()
  window.speechSynthesis.speak(u)
}

function Lane({ l, openSource }) {
  return (
    <div className={`g-lane g-${l.lane}`}>
      {l.label && <span className="g-lane-label">{l.label}</span>}
      <p>{l.text}</p>
      {l.citation && (
        <button className="cite" onClick={() => openSource(l.citation.unit, l.citation.quote)}>Open source · {l.citation.unit.label}</button>
      )}
    </div>
  )
}

function Thinking({ last }) {
  if (!last) return <p className="muted">Guru's reasoning about your answers appears here.</p>
  const ev = last.evidence
  return (
    <div className="g-thinking">
      {ev && (
        <div className="g-ev">
          <small>Last answer</small>
          <b>{EVIDENCE_LABEL[ev.kind] || ev.kind}{ev.heard ? ` · heard ${ev.heard}` : ''}</b>
          {ev.slip && <small>Slip pattern: {ev.slip.replace(/_/g, ' ')}</small>}
          {ev.shaky_reasoning && <small className="warn-text">Right answer, but a stated step follows a buggy rule</small>}
          {ev.alternatives?.length > 0 && <small>Could be: {ev.alternatives.join(' or ')}</small>}
        </div>
      )}
      {last.move && <div className="g-move"><small>Next move</small><b>{MOVE_LABEL[last.move.action] || last.move.action}</b>
        {last.move.why && <small>{last.move.why}</small>}</div>}
      <h4>Hypotheses</h4>
      {(last.hypotheses || []).length === 0 && <p className="muted small">None yet. Guru never labels a misconception from one answer.</p>}
      {(last.hypotheses || []).map((h) => (
        <div key={h.misconception} className="g-hyp">
          <div className="row"><b className="grow">{h.name}</b><span className={`g-status s-${h.status}`}>{h.status.replace('_', ' ')}</span></div>
          <small className="muted">{h.belief}</small>
          <div className="bar"><div style={{ width: pct(h.posterior), background: h.status === 'confirmed' ? '#b3372b' : '#eeb155' }} /></div>
          <small className="muted">P = {h.posterior.toFixed(2)} · matched on {h.items_matched.length} item(s) · {h.probes} follow-up(s)</small>
        </div>
      ))}
    </div>
  )
}

export default function Guru({ student, openSource }) {
  const [turns, setTurns] = useState([])
  const [last, setLast] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [handsFree, setHandsFree] = useState(false)
  const [voiceOut, setVoiceOut] = useState(true)
  const [recLang, setRecLang] = useState(student.language === 'en' ? 'en-IN' : 'hi-IN')
  const [interim, setInterim] = useState('')
  const recRef = useRef(null)
  const endRef = useRef()
  const handsRef = useRef(handsFree)
  handsRef.current = handsFree
  const listeningRef = useRef(false)
  listeningRef.current = listening

  useEffect(() => {
    setTurns([]); setLast(null)
    api.get(`/api/guru/students/${student.id}/state`).then((st) => {
      setTurns(st.turns.map((t) => ({ role: t.role, text: t.text })))
      setLast({ mastery: st.mastery, concept: st.session?.concept || null, phase: st.session?.phase })
    }).catch(() => {})
  }, [student.id])
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [turns, busy])

  const listen = useCallback(() => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) { setError('This browser has no speech recognition. Use Chrome or Edge, or type below.'); return }
    try { recRef.current?.abort() } catch { /* not running */ }
    const rec = new SR()
    rec.lang = recLang
    rec.interimResults = true
    rec.maxAlternatives = 3
    rec.onspeechstart = () => { window.speechSynthesis?.cancel(); setSpeaking(false) }     // barge-in
    rec.onresult = (e) => {
      const res = e.results[e.results.length - 1]
      if (!res.isFinal) { setInterim(res[0].transcript); window.speechSynthesis?.cancel(); return }
      setInterim('')
      const alts = Array.from(res).slice(1).map((a) => a.transcript)
      const conf = typeof res[0].confidence === 'number' && res[0].confidence > 0 ? res[0].confidence : null
      send(res[0].transcript, conf, alts)
    }
    rec.onerror = (e) => { if (e.error !== 'no-speech' && e.error !== 'aborted') setError(`Microphone: ${e.error}`) }
    rec.onend = () => { listeningRef.current = false; setListening(false) }
    recRef.current = rec
    setListening(true)
    listeningRef.current = true
    rec.start()
  }, [recLang])  // eslint-disable-line react-hooks/exhaustive-deps

  const afterReply = (res) => {
    if (voiceOut) {
      setSpeaking(true)
      speakText(res.say, res.lang, () => { setSpeaking(false); if (handsRef.current && !listeningRef.current) listen() })
      if (handsRef.current) setTimeout(() => { if (!listeningRef.current) listen() }, 400)   // listen while speaking: barge-in
    } else if (handsRef.current) listen()
  }

  const call = async (path, body, shown) => {
    if (busy) return
    setError(''); setBusy(true)
    if (shown) setTurns((t) => [...t, { role: 'student', text: shown }])
    try {
      const res = await api.post(path, body)
      setTurns((t) => [...t, { role: 'guru', ...res }])
      setLast(res)
      afterReply(res)
    } catch (e) { setError(e.message) }
    setBusy(false)
  }

  const send = (message, asr_confidence = null, alternatives = null) => {
    if (!message?.trim()) return
    setText('')
    const fresh = !last?.concept
    if (fresh) return call('/api/guru/start', { student_id: student.id, text: message }, message)
    return call('/api/guru/turn', { student_id: student.id, text: message, asr_confidence, alternatives }, message)
  }

  const restart = async () => {
    await api.post(`/api/guru/students/${student.id}/reset`)
    window.speechSynthesis?.cancel()
    setLast((l) => ({ mastery: l?.mastery, concept: null })); setTurns([])
  }

  const mastery = last?.mastery || []
  return (
    <div className="page guru">
      <div className="guru-main">
        <div className="row">
          <div className="grow">
            <h1>Guru <small className="muted">· voice lesson</small></h1>
            <p className="lead">Talk to Guru in English, Hindi or Hinglish. Guru asks questions instead of giving answers, works out
              <i> why</i> an answer went wrong, and checks with a follow-up before deciding anything.</p>
          </div>
        </div>

        <div className="guru-thread">
          {turns.length === 0 && (
            <div className="guru-welcome">
              <div className={`orb ${listening ? 'on' : ''}`} onClick={listen} title="Tap and speak">🎙</div>
              <p>Tap the microphone and say <b>"Guruji, mujhe fractions samjhao"</b>, or pick a topic.</p>
              <div className="row wrap center">
                {STARTERS.map(([say, label]) => <button key={label} className="ghost" onClick={() => send(say)}>{label}</button>)}
              </div>
            </div>
          )}
          {turns.map((t, i) => t.role === 'student'
            ? <div key={i} className="bubble user">{t.text}</div>
            : (
              <div key={i} className="bubble assistant g-bubble">
                {(t.lanes || [{ lane: 'question', text: t.text, label: '' }]).map((l, j) => <Lane key={j} l={l} openSource={openSource} />)}
                {t.mastery_updates?.filter((u) => u.direct).map((u) => (
                  <span key={u.concept_id} className={`chip ${u.after >= u.before ? 'up' : 'down'}`}>
                    {u.name} {Math.round(u.before * 100)} → {Math.round(u.after * 100)}</span>
                ))}
                {t.say && <button className="ghost small" onClick={() => speakText(t.say, t.lang)}>Listen</button>}
              </div>
            ))}
          {interim && <div className="bubble user interim">{interim}…</div>}
          {busy && <div className="bubble assistant pending">Guru is thinking…</div>}
          {error && <p className="note bad">{error}</p>}
          <div ref={endRef} />
        </div>

        {turns.length > 0 && (
          <div className="row wrap chips-row">
            {CHIPS.map(([label, say]) => <button key={label} className="ghost small" disabled={busy} onClick={() => send(say)}>{label}</button>)}
            <button className="ghost small" onClick={restart}>New lesson</button>
          </div>
        )}

        <div className="composer guru-composer">
          <button className={`mic ${listening ? 'on' : ''}`} onClick={listen} disabled={listening} title="Speak">
            {listening ? 'Listening…' : speaking ? 'Speak to interrupt' : '🎙 Speak'}</button>
          <textarea rows={1} value={text} placeholder="…or type your answer, e.g. 'I think 3/9 because 1 plus 2 is 3'"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text) } }} />
          <button onClick={() => send(text)} disabled={busy || !text.trim()}>Send</button>
        </div>
        <div className="row wrap small-controls">
          <label className="check-row"><input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} /> Hands-free conversation</label>
          <label className="check-row"><input type="checkbox" checked={voiceOut} onChange={(e) => setVoiceOut(e.target.checked)} /> Guru speaks aloud</label>
          <label className="check-row">Listen in
            <select value={recLang} onChange={(e) => setRecLang(e.target.value)}>
              <option value="en-IN">English / Hinglish (en-IN)</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
            </select>
          </label>
        </div>
      </div>

      <aside className="guru-side">
        <div className="card">
          <h3>Guru's thinking</h3>
          <Thinking last={last} />
        </div>
        <div className="card">
          <h3>Your mastery <small className="muted">Bayesian knowledge tracing</small></h3>
          {mastery.map((m) => (
            <div key={m.concept_id} className="g-mastery">
              <div className="row"><small className="grow">{m.name}</small><small>{m.attempts ? pct(m.mastery) : '–'}</small></div>
              <div className="bar"><div style={{ width: pct(m.mastery), background: m.attempts ? masteryColor(m.mastery) : '#e6e0d6' }} /></div>
            </div>
          ))}
        </div>
      </aside>
    </div>
  )
}
