import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import TeachCard from '../TeachCard.jsx'

// Classroom Mode: one device (the teacher's phone, laptop or projector, or a shared tablet for a group) runs the lesson
// for everyone. Guru explains with pictures, asks the whole class, and the teacher says who answered what; each answer
// is stored under that student. Everything works by voice:
//   "Aaj class 6 ko fractions padhana hai" · "Aarav ne kaha 3 by 5" · "group 2 says 50" · "answers dikhao" ·
//   "agla sawaal" · "explain it" · "class khatam"

export default function ClassMode({ owner, agent, focus, lang = 'en', classId = null, concepts = [], title = 'Classroom mode' }) {
  const [live, setLive] = useState(null)
  const [summary, setSummary] = useState(null)
  const [form, setForm] = useState({ concept: 'm-frac-add', who: '', answer: '' })
  const [msg, setMsg] = useState('')
  const handler = useRef(null)
  const [cur, setCur] = useState(concepts)
  useEffect(() => { if (!concepts.length) api.get('/api/guru/curriculum').then((c) => setCur(c.concepts)).catch(() => {}) }, [concepts.length])
  const load = useCallback(() => api.get(`/api/school/live/${encodeURIComponent(owner)}`).then(setLive).catch(() => {}), [owner])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (focus?.data?.live !== undefined) { setLive(focus.data.live); if (focus.data.live_summary) setSummary(focus.data.live_summary) } }, [focus])
  const speak = (t) => agent?.speak?.({ say: t, lang })
  const say = async (text) => {
    const r = await api.post(`/api/school/live/${encodeURIComponent(owner)}/say`, { text, lang, class_id: classId })
    setLive(r.live || null)
    if (r.summary) setSummary(r.summary)
    return r
  }
  // voice on this screen: the explainer's "next step" first, then any classroom command
  useEffect(() => {
    const classroomCommand = /\d|answers?|jawab|reveal|results?|next|agla|agli|khatam|end the|band karo|explain|samjha|group|team|ne kaha|says?|said|bola|boli|:|padhana|teach/i
    agent?.setLocalHandler?.((text) => handler.current?.(text) || (classroomCommand.test(text) ? say(text).then((r) => ({ say: r.say })) : null))
    agent?.setPageContext?.({ screen: 'classroom_mode', concept: live?.concept_name, round: live?.round })
    return () => { agent?.setLocalHandler?.(null); agent?.setPageContext?.(null) }
  }, [agent, owner, live?.round])  // eslint-disable-line react-hooks/exhaustive-deps
  const register = (fn) => { handler.current = fn; return () => { if (handler.current === fn) handler.current = null } }

  const start = async () => { setSummary(null); const r = await api.post('/api/school/live/start', { owner, concept: form.concept, class_id: classId, lang }); setLive(r); speak(r.card.steps[0].say) }
  const record = async (e) => {
    e.preventDefault()
    try { const r = await api.post(`/api/school/live/${encodeURIComponent(owner)}/answer`, { who: form.who, answer: form.answer }); setLive(r); setForm({ ...form, who: '', answer: '' }); setMsg('') }
    catch (err) { setMsg(err.message) }
  }
  const act = async (what) => { const r = await say(what); speak(r.say) }

  if (!live) {
    return (
      <div className="page classmode">
        <h1>{title}</h1>
        <p className="lead">One screen for the whole class. Say “Aaj class ko fractions padhana hai”, or pick a topic. Then tell Guru who answered
          what (“Aarav ne kaha 3 by 5”, “group 2 says 50”). Every named student's answer is saved to their own profile.</p>
        {summary && <p className="note info">Last session: {summary.rounds} questions, {summary.answers} answers, {summary.correct} correct
          {summary.common_misconceptions?.length ? ` · most common: ${summary.common_misconceptions[0]}` : ''}.</p>}
        <div className="row">
          <select value={form.concept} onChange={(e) => setForm({ ...form, concept: e.target.value })}>
            {cur.filter((c) => c.id !== 'm-arith').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <button onClick={start}>Start</button>
        </div>
      </div>
    )
  }
  const t = live.tally
  return (
    <div className="page classmode">
      <div className="row"><h1 className="grow">{live.concept_name}</h1><span className="tag">question {live.round}</span>{live.class_name && <span className="tag">{live.class_name}</span>}
        {live.join_code && <span className="join-code" title="Group tablets join with this code">Join code <b>{live.join_code}</b></span>}</div>
      <TeachCard card={live.card} speak={speak} register={register} big />
      <div className="cm-question"><small>Question for everyone</small><p>{live.question}</p>
        <button className="ghost small" onClick={() => speak(live.question)}>🔊 Read aloud</button></div>
      <form onSubmit={record} className="row wrap">
        <input value={form.who} onChange={(e) => setForm({ ...form, who: e.target.value })} placeholder="Student or group (e.g. Aarav, group 2)" />
        <input value={form.answer} onChange={(e) => setForm({ ...form, answer: e.target.value })} placeholder="Their answer" style={{ width: 120 }} />
        <button disabled={!form.who || !form.answer}>Record</button>
        <button type="button" className="ghost" onClick={() => act('answers dikhao')}>Show answers</button>
        <button type="button" className="ghost" onClick={() => act('next question')}>Next question</button>
        <button type="button" className="ghost" onClick={() => act('end the class')}>End</button>
      </form>
      {msg && <p className="note bad">{msg}</p>}
      <div className="cm-answers">
        {live.answers.map((a, i) => (
          <span key={i} className={`chip ${live.revealed ? (a.correct ? 'up' : 'down') : ''}`}>{a.who}: {a.heard}{live.revealed && a.misconception ? ` · ${a.misconception}` : ''}</span>
        ))}
        {live.answers.length === 0 && <p className="muted">No answers yet. Say: “Aarav ne kaha …”</p>}
      </div>
      {live.revealed && t && (
        <div className="card">
          <h3>{t.correct} of {t.answered} correct · answer {live.key}</h3>
          <p className="small">{live.solution}</p>
          {t.misconceptions.map((m) => <p key={m.id} className="note warn small"><b>{m.name}</b>: {m.who.join(', ')}</p>)}
          {t.values.map((v) => <p key={v.value} className="small muted">{v.value}: {v.who.length} ({v.who.join(', ')})</p>)}
        </div>
      )}
    </div>
  )
}
