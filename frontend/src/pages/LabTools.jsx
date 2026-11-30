import React, { useEffect, useRef, useState } from 'react'
import { SPEECH_BCP, api, claimMic, pct } from '../api.js'

// The Mind Lab's hands-on tools: Socratic debate, show-your-working (draw / photo / type / speak),
// interactive experiments, the transfer test and the forgetting-radar quick check.
// Every tool reports back to the server, which checks the answer with exact arithmetic.

const SKILL_LABEL = { explain: 'Explains why', contradiction: 'Spots the contradiction', counterexample: 'Builds a counterexample', transfer: 'Transfers it' }

function Confidence({ value, onChange }) {
  return (
    <div className="lab-conf" role="radiogroup" aria-label="How sure are you?">
      <small>How sure?</small>
      {[[0.3, 'Guessing'], [0.6, 'Fairly'], [0.9, 'Certain']].map(([v, l]) => (
        <button key={l} role="radio" aria-checked={value === v} className={`pill ${value === v ? 'on' : ''}`} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  )
}

// --------------------------------------------------------------------------- debate

export function DebatePanel({ student, claims, onDone }) {
  const [d, setD] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef()
  useEffect(() => { endRef.current?.scrollIntoView({ block: 'nearest' }) }, [d])
  const start = async (claim) => { setD(await api.post(`/api/guru/students/${student.id}/debate/start`, { claim })) }
  const send = async () => {
    if (!text.trim()) return
    setBusy(true)
    try { const r = await api.post(`/api/guru/students/${student.id}/debate/turn`, { text }); setD(r); setText(''); if (r.done) onDone?.() } finally { setBusy(false) }
  }
  if (!d) {
    return (
      <div className="lab-panel-body">
        <p className="lab-muted">Guru takes a position and you have to defend, test and revise your reasoning. Pick a claim:</p>
        <div className="lab-claims">{claims.map((c) => (
          <button key={c.id} className="lab-tool" onClick={() => start(c.id)}><b>{c.title}</b><small>{c.concept_name}</small></button>
        ))}</div>
      </div>
    )
  }
  return (
    <div className="lab-panel-body">
      <div className="lab-skills">
        {Object.entries(d.skills).map(([k, v]) => <span key={k} className={`lab-skill ${v === true ? 'yes' : v === false ? 'no' : ''}`}>{v === true ? '✓' : v === false ? '✗' : '·'} {SKILL_LABEL[k]}</span>)}
      </div>
      <div className="lab-chat">
        {d.transcript.map((t, i) => <div key={i} className={`lab-msg ${t.who}`}><small>{t.who === 'guru' ? 'Guru' : 'You'}</small>{t.text}</div>)}
        <div ref={endRef} />
      </div>
      {!d.done ? (
        <div className="row">
          <input className="grow lab-input" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()}
            placeholder="Defend your answer…" autoFocus />
          <button className="lab-btn" onClick={send} disabled={busy}>Reply</button>
        </div>
      ) : <button className="lab-btn ghost" onClick={() => setD(null)}>Another debate</button>}
    </div>
  )
}

// --------------------------------------------------------------------------- show your working

function DrawPad({ canvasRef }) {
  const drawing = useRef(false)
  const [erase, setErase] = useState(false)
  useEffect(() => {
    const c = canvasRef.current, ctx = c.getContext('2d')
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, c.width, c.height)
  }, [canvasRef])
  const pos = (e) => { const r = canvasRef.current.getBoundingClientRect(); return [(e.clientX - r.left) * (canvasRef.current.width / r.width), (e.clientY - r.top) * (canvasRef.current.height / r.height)] }
  const down = (e) => { drawing.current = true; const ctx = canvasRef.current.getContext('2d'); ctx.beginPath(); ctx.moveTo(...pos(e)); canvasRef.current.setPointerCapture(e.pointerId) }
  const move = (e) => {
    if (!drawing.current) return
    const ctx = canvasRef.current.getContext('2d')
    ctx.strokeStyle = erase ? '#ffffff' : '#111827'; ctx.lineWidth = erase ? 18 : 3; ctx.lineCap = 'round'
    ctx.lineTo(...pos(e)); ctx.stroke()
  }
  const clear = () => { const c = canvasRef.current, ctx = c.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height) }
  return (
    <div>
      <canvas ref={canvasRef} width={720} height={300} className="lab-canvas" onPointerDown={down} onPointerMove={move}
        onPointerUp={() => { drawing.current = false }} aria-label="Drawing area for your working" />
      <div className="row"><button className={`pill ${!erase ? 'on' : ''}`} onClick={() => setErase(false)}>Pen</button>
        <button className={`pill ${erase ? 'on' : ''}`} onClick={() => setErase(true)}>Eraser</button>
        <button className="pill" onClick={clear}>Clear</button></div>
    </div>
  )
}

export function WorkingPanel({ student, onDone }) {
  const [mode, setMode] = useState('type')
  const [lines, setLines] = useState('')
  const [narration, setNarration] = useState('')
  const [listening, setListening] = useState(false)
  const [res, setRes] = useState(null)
  const [stepSay, setStepSay] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [useLesson, setUseLesson] = useState(true)
  const canvasRef = useRef()
  const recRef = useRef(null)
  useEffect(() => () => { try { recRef.current?.stop() } catch { /* idle */ } }, [])

  const listen = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) { setErr('Speech recognition needs Chrome or Edge.'); return }
    if (listening) { recRef.current?.stop(); return }
    claimMic()                                     // the voice dock lets go of the microphone first
    const rec = new SR(); rec.continuous = true; rec.interimResults = false; rec.lang = SPEECH_BCP[student.language] || 'hi-IN'
    rec.onresult = (e) => setNarration((n) => (n + ' ' + Array.from(e.results).slice(e.resultIndex).map((r) => r[0].transcript).join(' ')).trim())
    rec.onerror = (e) => { if (e.error !== 'no-speech' && e.error !== 'aborted') setErr(`Microphone: ${e.error}`) }
    rec.onend = () => setListening(false)
    recRef.current = rec
    try { rec.start(); setListening(true) } catch (e) { setErr(`Microphone: ${e.message}`) }
  }
  const done = (r) => { setRes(r); setStepSay(null); onDone?.() }
  const checkTyped = async () => {
    setBusy(true); setErr('')
    try { done(await api.post(`/api/guru/students/${student.id}/working`, { lines: lines.split('\n'), narration, use_lesson_problem: useLesson })) }
    catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const checkImage = async (blob) => {
    setBusy(true); setErr('')
    const form = new FormData(); form.append('file', blob, 'working.png'); form.append('narration', narration); form.append('use_lesson_problem', useLesson)
    try { done(await api.upload(`/api/guru/students/${student.id}/working/image`, form)) } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const checkDrawing = () => canvasRef.current.toBlob((b) => checkImage(b), 'image/png')
  const pointAt = async (i) => setStepSay(await api.get(`/api/guru/students/${student.id}/working/step/${i}`))

  return (
    <div className="lab-panel-body">
      <div className="row wrap">
        {[['type', 'Type steps'], ['draw', 'Draw'], ['photo', 'Photo of handwriting']].map(([k, l]) => <button key={k} className={`pill ${mode === k ? 'on' : ''}`} onClick={() => setMode(k)}>{l}</button>)}
        <label className="lab-check"><input type="checkbox" checked={useLesson} onChange={(e) => setUseLesson(e.target.checked)} /> check against my current Guru question</label>
      </div>
      {mode === 'type' && <textarea className="lab-input" rows={5} value={lines} onChange={(e) => setLines(e.target.value)}
        placeholder={'One step per line, e.g.\n2x + 3 = 11\n2x = 8\nx = 4'} />}
      {mode === 'draw' && <DrawPad canvasRef={canvasRef} />}
      {mode === 'photo' && <input type="file" accept="image/*" capture="environment" onChange={(e) => e.target.files[0] && checkImage(e.target.files[0])} />}
      <div className="row wrap">
        <button className={`pill ${listening ? 'on' : ''}`} onClick={listen}>{listening ? '■ Stop' : '🎙 Speak while writing'}</button>
        {narration && <small className="lab-muted grow">“{narration}”</small>}
        {mode === 'type' && <button className="lab-btn" onClick={checkTyped} disabled={busy || !lines.trim()}>Check my working</button>}
        {mode === 'draw' && <button className="lab-btn" onClick={checkDrawing} disabled={busy}>{busy ? 'Reading…' : 'Ask Guru to inspect'}</button>}
      </div>
      {err && <p className="lab-note bad">{err}</p>}
      {res && (
        <div className={`lab-verdict v-${res.verdict}`}>
          {res.problem && <small className="lab-muted">Question: {res.problem.text}</small>}
          <p><b>{res.summary}</b></p>
          {res.transcription && <small className="lab-muted">Guru read your writing as {res.transcription.lines.length} line(s){res.transcription.diagram ? ` · ${res.transcription.diagram}` : ''}.</small>}
          <ol className="lab-steps">
            {res.steps.map((s, i) => (
              <li key={i} className={s.ok === true ? 'ok' : s.ok === false ? 'bad' : 'unk'}>
                <button className="lab-step" onClick={() => pointAt(i)} title="Point to this step">
                  <span>{s.ok === true ? '✓' : s.ok === false ? '✗' : '?'}</span><code>{s.line}</code>
                  {s.misconceptions.map((m) => <em key={m.id}>{m.name}</em>)}
                </button>
              </li>
            ))}
          </ol>
          {stepSay && <p className="lab-note">👉 {stepSay.say}</p>}
          {res.recorded && <small className="lab-muted">Recorded as evidence: {res.recorded.evidence}{res.recorded.shaky ? ' (shaky reasoning)' : ''}.</small>}
        </div>
      )}
    </div>
  )
}

// --------------------------------------------------------------------------- experiments

function FractionBarLab({ spec, onSubmit }) {
  const [pieces, setPieces] = useState(spec.params.den)
  const [shaded, setShaded] = useState([])
  const moves = useRef([])
  const setP = (n) => { setPieces(n); setShaded([]); moves.current.push({ set: 'pieces', value: n }) }
  const toggle = (i) => { setShaded((s) => s.includes(i) ? s.filter((x) => x !== i) : [...s, i]); moves.current.push({ shade: i }) }
  return (
    <div>
      <div className="row"><small>Pieces</small><input type="range" min={1} max={spec.params.max_pieces} value={pieces} onChange={(e) => setP(+e.target.value)} /><b>{pieces}</b></div>
      <svg width="100%" viewBox="0 0 600 60" className="lab-exp-svg" role="img" aria-label={`${shaded.length} of ${pieces} pieces shaded`}>
        {Array.from({ length: pieces }).map((_, i) => (
          <rect key={i} x={(i * 600) / pieces + 1} y={4} width={600 / pieces - 2} height={52} rx={4} className={shaded.includes(i) ? 'vis-on' : 'vis-off'}
            onClick={() => toggle(i)} style={{ cursor: 'pointer' }} />
        ))}
      </svg>
      <p className="lab-muted">{shaded.length}/{pieces} shaded</p>
      <button className="lab-btn" onClick={() => onSubmit({ moves: moves.current, final: { pieces, shaded } })}>Done</button>
    </div>
  )
}

function PercentGridLab({ spec, onSubmit }) {
  const [shaded, setShaded] = useState([])
  const [value, setValue] = useState('')
  const moves = useRef([])
  const toggle = (i) => { setShaded((s) => s.includes(i) ? s.filter((x) => x !== i) : [...s, i]); moves.current.push({ shade: i }) }
  const fillRow = (r) => { const row = Array.from({ length: 10 }, (_, k) => r * 10 + k); setShaded((s) => [...new Set([...s, ...row])]); moves.current.push({ row: r }) }
  return (
    <div className="row wrap">
      <svg width={220} height={220} role="img" aria-label={`${shaded.length} of 100 squares shaded`}>
        {Array.from({ length: 100 }).map((_, i) => (
          <rect key={i} x={(i % 10) * 22} y={Math.floor(i / 10) * 22} width={20} height={20} rx={3} className={shaded.includes(i) ? 'vis-on' : 'vis-off'}
            onClick={() => toggle(i)} style={{ cursor: 'pointer' }} />
        ))}
      </svg>
      <div className="grid">
        <small>{shaded.length} squares shaded</small>
        <div className="row wrap">{Array.from({ length: 10 }).map((_, r) => <button key={r} className="pill" onClick={() => fillRow(r)}>row {r + 1}</button>)}</div>
        <button className="pill" onClick={() => { setShaded([]); moves.current.push({ clear: true }) }}>Clear</button>
        <label>Shaded part is worth ₹<input className="lab-input" value={value} onChange={(e) => setValue(e.target.value)} /></label>
        <button className="lab-btn" onClick={() => onSubmit({ moves: moves.current, final: { shaded, value } })}>Done</button>
      </div>
    </div>
  )
}

function BalanceLab({ spec, onSubmit }) {
  const { a, b, c } = spec.params
  const [L, setL] = useState({ x: a, k: b })
  const [R, setR] = useState(c)
  const [amt, setAmt] = useState(b)
  const moves = useRef([])
  const op = (kind, side) => {
    moves.current.push({ op: kind, side, amount: amt })
    if (kind === 'subtract') { if (side !== 'right') setL((l) => ({ ...l, k: l.k - amt })); if (side !== 'left') setR((r) => r - amt) }
    if (kind === 'divide' && amt) { if (side !== 'right') setL((l) => ({ x: l.x / amt, k: l.k / amt })); if (side !== 'left') setR((r) => r / amt) }
  }
  const solved = L.x === 1 && L.k === 0
  const tilt = Math.max(-12, Math.min(12, ((L.x * ((c - b) / a) + L.k) - R) * 2))
  return (
    <div>
      <svg width="100%" viewBox="0 0 400 140" className="lab-exp-svg" role="img" aria-label="Balance scale">
        <line x1={200} y1={40} x2={200} y2={130} className="vis-stroke" />
        <g transform={`rotate(${-tilt} 200 40)`}>
          <line x1={60} y1={40} x2={340} y2={40} className="vis-stroke" />
          <rect x={20} y={50} width={150} height={50} rx={8} className="vis-pan" />
          <rect x={230} y={50} width={150} height={50} rx={8} className="vis-pan" />
          <text x={95} y={80} textAnchor="middle" className="vis-text">{+L.x.toFixed(2)}x {L.k >= 0 ? '+' : '−'} {Math.abs(+L.k.toFixed(2))}</text>
          <text x={305} y={80} textAnchor="middle" className="vis-text">{+R.toFixed(2)}</text>
        </g>
      </svg>
      <div className="row wrap">
        <label className="row">Amount <input className="lab-input" style={{ width: 70 }} type="number" value={amt} onChange={(e) => setAmt(+e.target.value)} /></label>
        <button className="pill" onClick={() => op('subtract', 'both')}>− from both pans</button>
        <button className="pill" onClick={() => op('divide', 'both')}>÷ both pans</button>
        <button className="pill" onClick={() => op('subtract', 'left')}>− from left only</button>
      </div>
      <p className="lab-muted">{solved ? `x = ${+R.toFixed(2)}` : 'Get x alone on the left.'}</p>
      <button className="lab-btn" onClick={() => onSubmit({ moves: moves.current, final: { x: solved ? String(+R.toFixed(4)) : 'none', solved } })}>Done</button>
    </div>
  )
}

function DiceLab({ spec, onSubmit }) {
  const [pred, setPred] = useState('')
  const [counts, setCounts] = useState(Array(13).fill(0))
  const [rolls, setRolls] = useState(0)
  const roll = (n) => {
    const c = [...counts]
    for (let i = 0; i < n; i++) c[1 + Math.ceil(Math.random() * 6) + Math.floor(Math.random() * 6)]++
    setCounts(c); setRolls((r) => r + n)
  }
  const max = Math.max(1, ...counts)
  const t = spec.params.target
  return (
    <div>
      <label className="row">My prediction for P(total = {t}) <input className="lab-input" value={pred} onChange={(e) => setPred(e.target.value)} placeholder="e.g. 1/6" /></label>
      <div className="row"><button className="pill" onClick={() => roll(100)}>Roll 100</button><button className="pill" onClick={() => roll(1000)}>Roll 1000</button><button className="pill" onClick={() => roll(5000)}>Roll 5000</button><small>{rolls} rolls</small></div>
      <svg width="100%" viewBox="0 0 440 120" className="lab-exp-svg" role="img" aria-label="Histogram of dice totals">
        {counts.slice(2).map((v, i) => (
          <g key={i}><rect x={i * 40 + 4} y={110 - (v / max) * 100} width={32} height={(v / max) * 100} className={i + 2 === t ? 'vis-on' : 'vis-off'} />
            <text x={i * 40 + 20} y={119} textAnchor="middle" className="vis-text small">{i + 2}</text></g>
        ))}
      </svg>
      {rolls > 0 && <p className="lab-muted">Observed: {counts[t]}/{rolls} = {(counts[t] / rolls).toFixed(3)}</p>}
      <button className="lab-btn" disabled={!pred} onClick={() => onSubmit({ moves: [{ predict: pred }, { rolls }], final: { prediction: pred, rolls } })}>Done</button>
    </div>
  )
}

function AnglesLab({ spec, onSubmit }) {
  const [a1, setA1] = useState(spec.params.a1)
  const [a2, setA2] = useState(spec.params.a2)
  const [ans, setAns] = useState('')
  const moves = useRef([])
  const a3 = 180 - a1 - a2
  const r = (d) => (d * Math.PI) / 180
  const B = [40, 160], C = [360, 160]
  const tanA = Math.tan(r(a1)), tanB = Math.tan(r(a2))
  const x = (320 * tanB) / (tanA + tanB) + 40
  const A = [x, 160 - (x - 40) * tanA]
  return (
    <div>
      <svg width="100%" viewBox="0 0 400 180" className="lab-exp-svg" role="img" aria-label={`Triangle with angles ${a1}, ${a2}, ${a3}`}>
        <polygon points={[A, B, C].map((p) => p.join(',')).join(' ')} className="vis-pan" />
        <text x={B[0] + 18} y={B[1] - 6} className="vis-text">{a1}°</text>
        <text x={C[0] - 40} y={C[1] - 6} className="vis-text">{a2}°</text>
        <text x={A[0] - 10} y={Math.max(14, A[1] + 22)} className="vis-text">{a3 > 0 ? '?' : '✗'}</text>
      </svg>
      <div className="row"><small>Angle 1</small><input type="range" min={10} max={150} value={a1} onChange={(e) => { setA1(+e.target.value); moves.current.push({ a1: +e.target.value }) }} />
        <small>Angle 2</small><input type="range" min={10} max={150} value={a2} onChange={(e) => { setA2(+e.target.value); moves.current.push({ a2: +e.target.value }) }} /></div>
      <label className="row">For the original {spec.params.a1}° and {spec.params.a2}°, the third angle is <input className="lab-input" style={{ width: 70 }} value={ans} onChange={(e) => setAns(e.target.value)} />°</label>
      <button className="lab-btn" onClick={() => onSubmit({ moves: moves.current, final: { a3: +ans } })}>Done</button>
    </div>
  )
}

const LAB = { fraction_bar: FractionBarLab, percent_grid: PercentGridLab, balance: BalanceLab, dice: DiceLab, angles: AnglesLab }

export function ExperimentPanel({ student, types, initial, onDone }) {
  const [spec, setSpec] = useState(initial || null)
  const [result, setResult] = useState(null)
  useEffect(() => { if (initial) { setSpec(initial); setResult(null) } }, [initial])
  const create = async (type) => { setResult(null); setSpec(await api.post(`/api/guru/students/${student.id}/experiments`, { type })) }
  const submit = async (inter) => { setResult(await api.post(`/api/guru/students/${student.id}/experiments/${spec.id}/result`, inter)); onDone?.() }
  const W = spec && LAB[spec.type]
  return (
    <div className="lab-panel-body">
      <div className="row wrap">{Object.entries(types).map(([k, l]) => <button key={k} className={`pill ${spec?.type === k ? 'on' : ''}`} onClick={() => create(k)}>{l}</button>)}</div>
      {spec && <p><b>{spec.task}</b></p>}
      {W && !result && <W key={spec.id} spec={spec} onSubmit={submit} />}
      {result && (
        <div className={`lab-verdict ${result.success ? 'v-correct' : 'v-wrong_step'}`}>
          <p><b>{result.success ? 'Nailed it.' : 'Not yet.'}</b> {result.feedback}</p>
          <small className="lab-muted">Strategy: {result.strategy.replace(/_/g, ' ')} · {result.moves} moves. {result.evidence_note}</small>
          <div><button className="lab-btn ghost" onClick={() => create(spec.type)}>Try another</button></div>
        </div>
      )}
      {!spec && <p className="lab-muted">Pick an experiment. Guru watches how you interact, not only the final answer.</p>}
    </div>
  )
}

// --------------------------------------------------------------------------- transfer test

export function TransferPanel({ student, concepts, onDone }) {
  const [concept, setConcept] = useState(concepts[0]?.concept_id || 'm-pct')
  const [t, setT] = useState(null)
  const [answers, setAnswers] = useState({})
  const [conf, setConf] = useState({})
  const start = async () => { setAnswers({}); setT(await api.post(`/api/guru/students/${student.id}/transfer/start`, { concept, n: 3 })) }
  const answer = async (i) => {
    const r = await api.post(`/api/guru/students/${student.id}/transfer/answer`, { index: i, text: answers[i] || '', confidence: conf[i] ?? null })
    setT(r); if (r.done) onDone?.()
  }
  return (
    <div className="lab-panel-body">
      <p className="lab-muted">Same idea, unfamiliar setting. If it only works in the story you learned it in, it isn't full mastery yet.</p>
      <div className="row">
        <select className="lab-input" value={concept} onChange={(e) => setConcept(e.target.value)}>
          {concepts.map((c) => <option key={c.concept_id} value={c.concept_id}>{c.name}</option>)}
        </select>
        <button className="lab-btn" onClick={start}>Start transfer test</button>
      </div>
      {t?.items.map((it) => (
        <div key={it.index} className="lab-q">
          <span className="lab-tag">{it.context_label}</span>
          <p>{it.question}</p>
          {it.result ? (
            <p className={it.result === 'correct' ? 'good' : 'bad'}>{it.result === 'correct' ? '✓ Right' : `Not yet · answer ${it.answer}`} <small className="lab-muted">{it.result !== 'correct' && it.solution}</small></p>
          ) : (
            <div className="row wrap">
              <input className="lab-input" value={answers[it.index] || ''} onChange={(e) => setAnswers({ ...answers, [it.index]: e.target.value })} placeholder="Your answer" />
              <Confidence value={conf[it.index]} onChange={(v) => setConf({ ...conf, [it.index]: v })} />
              <button className="lab-btn" onClick={() => answer(it.index)}>Answer</button>
            </div>
          )}
        </div>
      ))}
      {t?.done && t.score && (
        <p className="lab-note">Mastery {pct(t.score.mastery)} · Transfer {t.score.transfer == null ? '–' : pct(t.score.transfer)} ({t.score.correct}/{t.score.items} in unfamiliar settings) · <b>{t.score.status.replace('-', ' ')}</b></p>
      )}
    </div>
  )
}

// --------------------------------------------------------------------------- forgetting-radar quick check

export function RadarCheck({ student, concept, onClose }) {
  const [q, setQ] = useState(null)
  const [text, setText] = useState('')
  const [conf, setConf] = useState(null)
  const [res, setRes] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.post(`/api/guru/students/${student.id}/radar/check`, { concept }).then(setQ).catch((e) => setErr(e.message)) }, [student.id, concept])
  const send = async () => {
    const r = await api.post(`/api/guru/students/${student.id}/radar/answer`, { text, confidence: conf })
    if (r.error) setErr(r.error); else setRes(r)
  }
  return (
    <div className="lab-modal-back" onClick={() => onClose(!!res)}>
      <div className="lab-modal" onClick={(e) => e.stopPropagation()}>
        <h3>Quick memory check</h3>
        {err && <p className="lab-note bad">{err}</p>}
        {q && !res && (<>
          <p className="lab-muted">{q.say}</p>
          <p><b>{q.question}</b></p>
          <input className="lab-input" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} autoFocus placeholder="Say or type the number" />
          <Confidence value={conf} onChange={setConf} />
          <button className="lab-btn" onClick={send} disabled={!text.trim()}>Check</button>
        </>)}
        {res && (<>
          <p className={res.correct ? 'good' : 'bad'}><b>{res.correct ? 'Still remembered.' : `Answer: ${res.answer}.`}</b> {!res.correct && res.solution}</p>
          {res.after && <p className="lab-muted">Predicted recall {pct(res.before.recall)} → {pct(res.after.recall)}. Next check in about{' '}
            {Math.max(0, Math.round(res.after.days_to_threshold))} days (was {Math.max(0, Math.round(res.before.days_to_threshold))}).</p>}
          <button className="lab-btn" onClick={() => onClose(true)}>Close</button>
        </>)}
      </div>
    </div>
  )
}
