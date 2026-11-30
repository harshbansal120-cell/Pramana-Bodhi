import React, { useCallback, useEffect, useRef, useState } from 'react'
import { niceDate } from '../components/ui.jsx'
import { api, pct } from '../api.js'

// The student's day: what to study (from pending homework, fading concepts, exams and the next concept), homework and
// quizzes to do, the teacher's material to read, and exams. Voice works here too:
//   "Explain the third paragraph" · "Read question two aloud" · "Why is option B incorrect?" · "Give me a harder question"

const ORD = { first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10,
  pehla: 1, pehli: 1, doosra: 2, doosri: 2, dusra: 2, teesra: 3, teesri: 3, chautha: 4, chauthi: 4, paanchva: 5, last: -1 }
const fmtDate = (t) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }) : 'no due date')

function numberIn(text) {
  const m = text.match(/(\d+)/)
  if (m) return +m[1]
  const w = Object.keys(ORD).find((k) => new RegExp(`\\b${k}\\b`, 'i').test(text))
  return w ? ORD[w] : null
}

function Homework({ student, id, onBack, speakText, register }) {
  const [d, setD] = useState(null)
  const [answers, setAnswers] = useState({})
  const [focus, setFocus] = useState(0)
  const [extra, setExtra] = useState({})
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => api.get(`/api/school/assignments/${id}/student/${student.id}`).then((r) => { setD(r); setAnswers(r.answers || {}) }), [id, student.id])
  useEffect(() => { load() }, [load])
  const done = d && ['graded', 'needs_review', 'submitted'].includes(d.status)
  const save = (i, v) => { setAnswers({ ...answers, [i]: v }); if (!done) api.post(`/api/school/assignments/${id}/answer`, { student_id: student.id, idx: i, response: v }).catch(() => {}) }
  const [err, setErr] = useState('')
  const submit = async () => {
    if (busy) return                          // a second tap while submitting never submits twice
    setBusy(true); setErr('')
    try { await api.post(`/api/school/assignments/${id}/submit`, { student_id: student.id, answers }); await load() }
    catch (e) { setErr(`Could not submit: ${e.message}. Your answers are kept; try again.`) }
    finally { setBusy(false) }
  }
  const why = async (i, option = null) => {
    const r = await api.get(`/api/school/assignments/${id}/explain/${student.id}/${i}${option != null ? `?option=${option}` : ''}`)
    setExtra((x) => ({ ...x, [i]: { ...x[i], why: r.say } })); return r.say
  }
  const harder = async (i) => {
    const r = await api.get(`/api/school/assignments/${id}/harder/${i}`)
    setExtra((x) => ({ ...x, [i]: { ...x[i], harder: r } })); return `Here is a harder one: ${r.text}`
  }
  // voice commands while this assignment is open
  useEffect(() => register((text) => {
    if (!d) return null
    const n = numberIn(text)
    const idx = n ? (n === -1 ? d.assignment.items.length - 1 : n - 1) : focus
    const opt = text.match(/option\s*([a-d])\b/i)
    if (/(read|padh|sunao|bolo).*(question|sawal|sawaal)|(question|sawal).*(read|padh|sunao)/i.test(text)) {
      const it = d.assignment.items[idx]; setFocus(idx)
      return it ? Promise.resolve({ say: `Question ${idx + 1}. ${it.text}${it.options?.length ? ' Options: ' + it.options.map((o, k) => `${'ABCD'[k]}, ${o}`).join('. ') : ''}` }) : null
    }
    if (opt && /why|kyun|incorrect|wrong|galat|correct|sahi/i.test(text)) return why(idx, 'abcd'.indexOf(opt[1].toLowerCase())).then((say) => ({ say }))
    if (/why.*(wrong|incorrect)|galat kyun|kyun galat|explain.*(answer|mistake)/i.test(text)) return why(idx).then((say) => ({ say }))
    if (/harder|mushkil|tough|kathin|difficult/i.test(text) && /question|sawal|another|ek aur|give/i.test(text)) return harder(idx).then((say) => ({ say }))
    return null
  }), [d, focus])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <p className="muted">Loading…</p>
  const a = d.assignment
  return (
    <div className="card">
      <div className="row"><button className="ghost small" onClick={onBack}>← Back</button><h3 className="grow">{a.title}</h3>
        <small className="muted">{a.class_name} · due {fmtDate(a.due)}</small></div>
      {done && <p className="note info">Submitted{d.score != null ? ` · score ${pct(d.score)}` : ''}{d.status === 'needs_review' ? ' · written answers are with your teacher' : ''}</p>}
      <ol className="t-items">
        {a.items.map((it, i) => {
          const r = d.results[i]
          return (
            <li key={i} className={focus === i ? 'focus' : ''} onClick={() => setFocus(i)}>
              <div className="row"><span className="grow">{it.text}</span><button className="ghost small" onClick={() => speakText(it.text)}>🔊</button></div>
              {it.options?.length > 0 ? (
                <div className="row wrap">{it.options.map((o, k) => (
                  <button key={k} className={`small ${answers[i] === String(k) ? '' : 'ghost'}`} disabled={done} onClick={() => save(i, String(k))}>{'ABCD'[k]}. {o}</button>
                ))}</div>
              ) : it.type === 'subjective' ? (
                <textarea rows={3} disabled={done} value={answers[i] || ''} onChange={(e) => setAnswers({ ...answers, [i]: e.target.value })} onBlur={(e) => save(i, e.target.value)} />
              ) : (
                <input disabled={done} value={answers[i] || ''} onChange={(e) => setAnswers({ ...answers, [i]: e.target.value })} onBlur={(e) => save(i, e.target.value)} placeholder="Your answer" />
              )}
              {r && (
                <div className={`note ${r.correct ? 'info' : r.score == null ? 'warn' : 'bad'} small`}>
                  {r.correct ? '✓ Correct' : r.score == null ? 'Waiting for your teacher' : `Not yet. The answer is ${r.answer}. Let's look at how.`}
                  {!r.correct && r.score != null && <> <button className="ghost small" onClick={() => why(i)}>Why?</button></>}
                  {it.options?.length > 0 && !r.correct && r.score != null && it.options.map((_, k) => <button key={k} className="ghost small" onClick={() => why(i, k)}>Why not {'ABCD'[k]}?</button>)}
                  <button className="ghost small" onClick={() => harder(i)}>Harder one</button>
                </div>
              )}
              {extra[i]?.why && <p className="small">{extra[i].why}</p>}
              {extra[i]?.harder && <p className="small"><b>Practice:</b> {extra[i].harder.text} <details><summary>answer</summary>{extra[i].harder.answer} · {extra[i].harder.solution}</details></p>}
            </li>
          )
        })}
      </ol>
      {!done && <button onClick={submit} disabled={busy}>{busy ? 'Checking…' : 'Submit'}</button>}
      {err && <p className="note bad small" role="alert">{err}</p>}
    </div>
  )
}

function Reader({ student, id, onBack, speakText, register }) {
  const [c, setC] = useState(null)
  const [exp, setExp] = useState({})
  useEffect(() => { api.get(`/api/school/content/${id}?student_id=${student.id}`).then(setC) }, [id, student.id])
  const paras = (c?.unit_list || []).flatMap((u) => u.text.split(/\n\s*\n/).map((t) => ({ text: t.trim(), unit: u })).filter((p) => p.text.length > 30))
  const explain = async (i, question) => {
    const r = await api.post(`/api/school/content/${id}/explain`, { student_id: student.id, text: paras[i].text, question: question || 'Explain this simply.' })
    setExp((x) => ({ ...x, [i]: r.no_key && r.note ? `${r.note} ${r.say}` : r.say })); return r.say
  }
  useEffect(() => register((text) => {
    const n = numberIn(text)
    if (!n || !/(paragraph|para|passage|anuchchhed)/i.test(text)) return null
    const i = n === -1 ? paras.length - 1 : n - 1
    if (!paras[i]) return Promise.resolve({ say: `This material has ${paras.length} paragraphs.` })
    document.getElementById(`para-${i}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    if (/read|padh|sunao/i.test(text) && !/explain|samjha/i.test(text)) return Promise.resolve({ say: paras[i].text })
    return explain(i, text).then((say) => ({ say }))
  }), [c])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!c) return <p className="muted">Loading…</p>
  return (
    <div className="card">
      <div className="row"><button className="ghost small" onClick={onBack}>← Back</button><h3 className="grow">{c.title}</h3><span className="tag">{c.kind}</span></div>
      {c.file_url && c.kind === 'audio' && <audio controls src={c.file_url} style={{ width: '100%' }} />}
      {c.file_url && c.kind === 'video' && !c.source_id && <video controls src={c.file_url} style={{ width: '100%' }} />}
      {c.url && c.kind === 'video' && <p><a href={c.url} target="_blank" rel="noreferrer">Open the lecture video</a></p>}
      {c.body && <p>{c.body}</p>}
      {c.status === 'processing' && <p className="note warn">Your teacher's material is still being processed.</p>}
      {paras.map((p, i) => (
        <div key={i} id={`para-${i}`} className="reader-para">
          <small className="muted">¶{i + 1} · {p.unit.label}</small>
          <p>{p.text}</p>
          <div className="row"><button className="ghost small" onClick={() => speakText(p.text)}>🔊 Read aloud</button><button className="ghost small" onClick={() => explain(i)}>Explain</button></div>
          {exp[i] && <p className="note info small">{exp[i]}</p>}
        </div>
      ))}
      {!paras.length && c.file_url && <p><a href={c.file_url} target="_blank" rel="noreferrer">Open the file</a></p>}
    </div>
  )
}

export default function Today({ student, agent, setPage, refreshKey, focus }) {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(null)        // {kind:'homework'|'content', id}
  const handler = useRef(null)
  const [loadErr, setLoadErr] = useState('')
  const load = useCallback(() => api.get(`/api/school/students/${student.id}/today`).then((r) => { setD(r); setLoadErr('') }).catch((e) => setLoadErr(e.message)), [student.id])
  const retry = () => { setLoadErr(''); load() }
  useEffect(() => { load() }, [load, refreshKey])
  useEffect(() => { if (focus?.assignment) setOpen({ kind: 'homework', id: focus.assignment }); if (focus?.content) setOpen({ kind: 'content', id: focus.content }) }, [focus])
  useEffect(() => { agent?.setLocalHandler?.((text) => handler.current?.(text) || null); return () => agent?.setLocalHandler?.(null) }, [agent])
  const register = (fn) => { handler.current = fn; return () => { if (handler.current === fn) handler.current = null } }
  const speakText = (text) => agent?.speak?.({ say: text, lang: student.language === 'en' ? 'en' : 'hinglish' })
  if (loadErr && !d) return <div className="page"><p className="note bad" role="alert">Could not load this page: {loadErr}</p><button className="ghost" onClick={retry}>Try again</button></div>
  if (!d) return <p className="muted page">Loading…</p>
  if (open?.kind === 'homework') return <div className="page"><Homework student={student} id={open.id} onBack={() => { setOpen(null); load() }} speakText={speakText} register={register} /></div>
  if (open?.kind === 'content') return <div className="page"><Reader student={student} id={open.id} onBack={() => setOpen(null)} speakText={speakText} register={register} /></div>
  const go = (it) => {
    if (it.kind === 'homework') setOpen({ kind: 'homework', id: it.id })
    else if (it.kind === 'read') setOpen({ kind: 'content', id: it.id })
    else if (it.kind === 'revise') setPage('lab')
    else if (it.kind === 'learn') { setPage('guru'); agent?.send?.(`Teach me ${it.title}`) }
  }
  return (
    <div className="page today">
      <h1>Today</h1>
      <p className="lead">{d.say} <button className="ghost small" onClick={() => speakText(d.say)}>🔊</button></p>
      {d.classes.length === 0 && <p className="note warn">You're not in a class yet. Your teacher can add you; Guru lessons work anyway.</p>}
      <div className="grid three">
        {d.items.slice(0, 6).map((it, i) => (
          <button key={i} className="today-item" onClick={() => go(it)}>
            <small>{{ homework: '📝 Homework', revise: '🔁 Revise', exam: '📅 Exam', read: '📖 New material', learn: '✨ Learn next' }[it.kind]}</small>
            <b>{it.title}</b><span className="muted small">{it.why}</span>
          </button>
        ))}
      </div>
      <div className="grid two">
        <div className="card">
          <h3>Homework and quizzes</h3>
          {d.homework.length === 0 && <p className="muted">Nothing assigned.</p>}
          {d.homework.map((a) => (
            <div key={a.id} className="row hw-row" onClick={() => setOpen({ kind: 'homework', id: a.id })}>
              <span className="grow"><b>{a.title}</b><br /><small className="muted">{a.class_name} · {a.n_items} questions · due {fmtDate(a.due)}</small></span>
              <span className={`tag ${a.overdue ? 'kind-video' : ''}`}>{a.overdue ? 'overdue' : a.status.replace('_', ' ')}{a.score != null ? ` · ${pct(a.score)}` : ''}</span>
            </div>
          ))}
        </div>
        <div className="card">
          <h3>Class material</h3>
          {d.content.length === 0 && <p className="muted">Your teacher hasn't shared material yet.</p>}
          {d.content.map((c) => (
            <div key={c.id} className="row hw-row" onClick={() => setOpen({ kind: 'content', id: c.id })}>
              <span className="tag">{c.kind}</span><span className="grow">{c.title}{c.chapter ? <small className="muted"> · {c.chapter}</small> : null}</span>
            </div>
          ))}
          <h4>Exams</h4>
          {d.exams.length === 0 && <p className="muted small">No exams scheduled.</p>}
          {d.exams.map((e) => <p key={e.id} className="small"><b>{niceDate(e.day)}</b> {e.title}</p>)}
          {d.notes.length > 0 && <><h4>From your teacher</h4>{d.notes.slice(0, 3).map((n) => <p key={n.id} className="small">“{n.text}”</p>)}</>}
        </div>
      </div>
    </div>
  )
}
