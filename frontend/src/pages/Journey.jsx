import React, { useCallback, useEffect, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'
import TeachCard from '../TeachCard.jsx'

// My learning journey: what I have mastered, what I can now do alone, mistakes I no longer make, what to revise, my next
// goal; my learning gaps; my own path; revision with mixed practice; catch-up after absence; explain-it-back; and the
// evidence behind everything Pramana believes about me. Progress is only ever compared with my own earlier self.

const STANDING = { demonstrated: '#2f7d4f', 'partly demonstrated': '#b5cf6b', suspected: '#eeb155', difficulty: '#b3372b', 'not assessed': '#cfcac0' }

function Mixed({ sid, speak, initial }) {
  const [m, setM] = useState(initial || null)
  useEffect(() => { if (initial) setM(initial) }, [initial])
  const [ans, setAns] = useState({})
  const start = async () => setM(await api.post(`/api/core/students/${sid}/mixed`))
  const send = async (i) => setM(await api.post(`/api/core/students/${sid}/mixed/answer`, { index: i, text: ans[i] || '' }))
  if (!m) return <button className="ghost" onClick={start}>Start mixed practice</button>
  return (
    <div>
      <p className="muted small">{m.note}</p>
      {m.items.map((it) => (
        <div key={it.index} className="row wrap hw-row">
          <span className="grow">{it.question} <button className="ghost small" onClick={() => speak(it.question)}>🔊</button></span>
          {it.result ? <small className={it.result === 'correct' ? 'good' : 'try-text'}>{it.result === 'correct' ? '✓' : `Not yet (answer ${it.answer})`} · {it.concept}</small> : (
            <><input style={{ width: 90 }} value={ans[it.index] || ''} onChange={(e) => setAns({ ...ans, [it.index]: e.target.value })} />
              <button className="small" onClick={() => send(it.index)}>Check</button></>
          )}
        </div>
      ))}
    </div>
  )
}

function TeachBack({ sid, concepts }) {
  const [concept, setConcept] = useState(concepts[0]?.id || 'm-frac-add')
  const [text, setText] = useState('')
  const [r, setR] = useState(null)
  const send = async () => setR(await api.post(`/api/core/students/${sid}/teachback`, { concept, text }))
  return (
    <div className="grid">
      <div className="row"><select value={concept} onChange={(e) => setConcept(e.target.value)}>{concepts.filter((c) => c.id !== 'm-arith').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
      <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Explain it in your own words, as if teaching a friend…" />
      <button onClick={send} disabled={text.split(' ').length < 3}>Check my explanation</button>
      {r && <p className={`note ${r.understands === 'yes' ? 'info' : 'warn'} small`}><b>{r.understands === 'yes' ? 'You really understand it.' : r.understands === 'partly' ? 'Partly there.' : 'Not yet.'}</b> {r.feedback}
        {r.ideas_hit.length > 0 && <><br />You explained: {r.ideas_hit.join('; ')}</>}</p>}
    </div>
  )
}

export default function Journey({ student, agent, refreshKey, focus }) {
  const [st, setSt] = useState(null)
  const [j, setJ] = useState(null)
  const [led, setLed] = useState(null)
  const [rev, setRev] = useState([])
  const [cu, setCu] = useState(null)
  const [rem, setRem] = useState(null)
  const [wk, setWk] = useState([])
  const [cur, setCur] = useState([])
  const [level, setLevel] = useState({ concept: 'm-pct', grade: 5, card: null })
  const [check, setCheck] = useState(null)
  // the voice started a check test ("diagnostic test", "mock exam" without a course): show it here
  useEffect(() => { if (focus?.data?.recovery_check?.items) setCheck({ ...focus.data.recovery_check, answers: {}, results: {} }) }, [focus?.n])  // eslint-disable-line react-hooks/exhaustive-deps
  const [style, setStyle] = useState(null)
  const sid = student.id
  useEffect(() => { api.get(`/api/core/students/${sid}/style`).then(setStyle).catch(() => {}) }, [sid, refreshKey])
  const chooseStyle = async (mode) => setStyle(await api.post(`/api/core/students/${sid}/style`, { mode }))
  const speak = (t) => agent?.speak?.({ say: t, lang: student.language === 'en' ? 'en' : 'hinglish' })
  const [loadErr, setLoadErr] = useState('')
  const load = useCallback(() => {
    setLoadErr('')
    const fail = (e) => setLoadErr(e.message)          // was: any failed request left "Loading…" on screen forever
    api.get(`/api/core/students/${sid}/state`).then(setSt).catch(fail)
    api.get(`/api/core/students/${sid}/journey`).then(setJ).catch(fail)
    api.get(`/api/core/students/${sid}/ledger`).then(setLed).catch(() => {})
    api.get(`/api/core/students/${sid}/revision`).then(setRev).catch(() => {})
    api.get(`/api/core/students/${sid}/catch-up`).then(setCu).catch(() => {})
    api.get(`/api/core/students/${sid}/remedial`).then(setRem).catch(() => {})
    api.get(`/api/core/students/${sid}/weekly`).then(setWk).catch(() => {})
    api.get('/api/guru/curriculum').then((c) => setCur(c.concepts)).catch(() => {})
  }, [sid])
  useEffect(() => { load() }, [load, refreshKey])
  useEffect(() => { if (j?.new_milestones?.length) { speak(`Well done! ${j.new_milestones[0].text}.`); api.get(`/api/core/students/${sid}/journey?seen=true`) } }, [j?.new_milestones?.length])  // eslint-disable-line react-hooks/exhaustive-deps
  const atLevel = async () => setLevel({ ...level, card: await api.get(`/api/core/explain/${level.concept}?grade=${level.grade}&lang=${student.language === 'en' ? 'en' : 'hinglish'}`) })
  const startCheck = async () => setCheck({ ...(await api.post(`/api/core/students/${sid}/recovery-check`)), answers: {}, results: {} })
  const answerCheck = async (i) => { const r = await api.post(`/api/core/students/${sid}/recovery-check/answer`, { index: i, text: check.answers[i] || '' }); setCheck({ ...check, results: { ...check.results, [i]: r } }); if (r.done) load() }
  useEffect(() => agent?.registerActions?.([
    { id: 'mixed_start', label: 'Start mixed revision practice', keywords: ['mixed', 'revision', 'practice', 'revise'], run: () => document.querySelector('#j-mixed button')?.click() },
    { id: 'recovery_start', label: 'Take the recovery check', keywords: ['recovery', 'check', 'catch', 'test'], run: startCheck },
  ]), [agent, sid])  // eslint-disable-line react-hooks/exhaustive-deps
  const retry = () => load()
  if (loadErr && (!st || !j)) return <div className="page"><p className="note bad" role="alert">Could not load this page: {loadErr}</p><button className="ghost" onClick={retry}>Try again</button></div>
  if (!st || !j) return <p className="muted page">Loading…</p>
  const g = st.gaps
  return (
    <div className="page journey">
      <h1>My learning journey</h1>
      <p className="lead">{j.note} Everything here comes from what you actually did, and you can see the evidence at the bottom.</p>
      {j.new_milestones?.length > 0 && <div className="note info">🎉 {j.new_milestones.map((m) => m.text).join(' · ')}</div>}
      <div className="grid four">
        <div className="stat"><b>{j.mastered.length}</b><small>concepts mastered</small></div>
        <div className="stat"><b>{j.can_solve_alone.length}</b><small>I can solve on my own</small></div>
        <div className="stat"><b>{j.mistakes_no_longer_made.length}</b><small>mistakes I no longer make</small></div>
        <div className="stat"><b>{j.to_revise.length}</b><small>to revise soon</small></div>
      </div>
      {style && (
        <div className="card style-card">
          <h3>How Guru talks with me <small className="muted">learned from the way I talk{style.observed ? ` (${style.observed} things I said)` : ''}</small></h3>
          <p className="small">{{ casual: 'Like a friend: relaxed, “tum”, my own words now and then.', friendly: 'Warm and friendly, simple words.',
            polite: 'Polite and warm (“aap”), because that is how I talk.', formal: 'Formal and respectful.' }[style.register]}
            {style.fillers?.length > 0 && <> Uses my words: {style.fillers.map((f) => `“${f}”`).join(', ')}.</>}
            {style.energy === 'excited' && ' Celebrates with energy.'}{style.short && ' Keeps it short.'}</p>
          <div className="row wrap">
            {[[null, 'Follow how I talk'], ['casual', 'Like a friend'], ['formal', 'Formal']].map(([m, l]) => (
              <button key={l} className={`chip ${(style.override || null) === m ? 'on' : ''}`} onClick={() => chooseStyle(m)}>{l}</button>))}
          </div>
          <small className="muted">Or just say: “dost ki tarah baat karo”, “formal raho”, “jaise pehle baat karo”.</small>
        </div>
      )}
      <div className="card next-goal"><small>My next goal</small><h3>{j.next_goal.name}</h3><p className="muted small">Because {j.next_goal.why}.</p></div>

      <div className="grid two">
        <div className="card">
          <h3>My learning gaps</h3>
          {[['Never fully understood', g.never_understood], ['Starting to forget', g.forgetting], [`Needed before ${g.missing_prerequisites.for.name}`, g.missing_prerequisites.concepts],
            ['Improving fast', g.rapid_improvement]].map(([label, xs]) => (
            <p key={label} className="small"><b>{label}:</b> {xs.length ? xs.map((x) => x.name).join(', ') : <span className="muted">none</span>}</p>
          ))}
          {g.repeated_mistakes.map((m) => <p key={m.belief} className="small bad-text">Repeated mistake: {m.belief}</p>)}
          {rem && rem.steps.length > 0 && (<>
            <h4>My path to {rem.target.name}</h4>
            <ol className="small">{rem.steps.map((s) => <li key={s.concept_id} className={s.status === 'now' ? 'good' : ''}>{s.name} <span className="muted">· {pct(s.mastery)} → goal {pct(s.goal)} · {s.why}</span></li>)}</ol>
            <button className="ghost small" onClick={startCheck}>Take the recovery check</button>
          </>)}
          {check && check.items.map((it) => (
            <div key={it.index} className="row wrap small"><span className="grow">{it.question}</span>
              {check.results[it.index] ? <span>{check.results[it.index].result === 'correct' ? '✓' : `Not yet (answer ${check.results[it.index].answer})`} {check.results[it.index].message}</span> : (
                <><input style={{ width: 80 }} onChange={(e) => setCheck({ ...check, answers: { ...check.answers, [it.index]: e.target.value } })} /><button className="small" onClick={() => answerCheck(it.index)}>Check</button></>)}
            </div>
          ))}
        </div>
        <div className="card">
          <h3>Revision plan <small className="muted">timed to your memory</small></h3>
          {rev.length === 0 && <p className="muted small">Learn a topic first; revision is scheduled from then.</p>}
          {rev.slice(0, 6).map((r) => <p key={r.concept_id} className="small"><b>{r.due_in_days <= 0 ? 'Now' : r.due_date}</b> · {r.name}: {r.activity} <span className="muted">(recall {pct(r.recall)})</span></p>)}
          <h4>Mixed practice</h4>
          <div id="j-mixed"><Mixed sid={sid} speak={speak} initial={focus?.data?.mixed} /></div>
          {cu?.absent_days?.length > 0 && (<><h4>Catch up after absence</h4><p className="small">{cu.summary}</p>
            {cu.plan.map((p) => <p key={p.concept_id} className="small">{p.status === 'ok' ? '✓' : '→'} {p.name} <span className="muted">· {p.why}</span></p>)}</>)}
        </div>
      </div>

      <div className="grid two">
        <div className="card">
          <h3>Explain it back <small className="muted">the best test of understanding</small></h3>
          <TeachBack sid={sid} concepts={cur} />
        </div>
        <div className="card">
          <h3>Explain it at my level</h3>
          <div className="row wrap">
            <select value={level.concept} onChange={(e) => setLevel({ ...level, concept: e.target.value })}>{cur.filter((c) => c.id !== 'm-arith').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            <select value={level.grade} onChange={(e) => setLevel({ ...level, grade: +e.target.value })}>{[4, 5, 6, 7, 8, 9].map((x) => <option key={x} value={x}>Class {x}</option>)}</select>
            <button className="ghost" onClick={atLevel}>Explain</button>
          </div>
          {level.card && <TeachCard card={level.card} speak={speak} />}
          <h4>Week by week</h4>
          <div className="weeks">{wk.map((w) => (
            <div key={w.week_start} className="week" title={`${w.answers} answers`}><div className="bar"><div style={{ width: pct(w.accuracy || 0), background: masteryColor(w.accuracy) }} /></div>
              <small>{w.week_start} · {w.answers} ans{w.accuracy != null ? ` · ${pct(w.accuracy)}` : ''}</small></div>
          ))}</div>
        </div>
      </div>

      {led && (
        <div className="card">
          <h3>The evidence <small className="muted">what Pramana knows, what it suspects, and what it hasn't seen yet</small></h3>
          <div className="row wrap">{led.standing.map((s) => (
            <span key={s.concept_id} className="chip" style={{ background: STANDING[s.standing], color: s.standing === 'not assessed' || s.standing === 'partly demonstrated' ? '#1f1b16' : '#fff' }}
              title={s.latest || ''}>{s.name}: {s.standing}</span>
          ))}</div>
          <div className="ledger">{led.entries.slice(0, 20).map((e, i) => (
            <p key={i} className="small"><span className={`tag ledger-${e.kind}`}>{e.kind === 'suspected' ? 'hypothesis' : e.kind === 'demonstrated' ? 'evidence' : 'difficulty'}</span>{' '}
              <b>{e.date}</b> · {e.observation}</p>
          ))}</div>
        </div>
      )}
    </div>
  )
}
