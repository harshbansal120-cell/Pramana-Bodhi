import React, { useCallback, useEffect, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'

// Teacher Intelligence Studio: class-wide misconceptions, gaps, groups and practice.
// Every number on this page is computed from students' recorded answers; spoken questions are
// answered from the same tables. Voice is the primary way in: the voice dock can open any section here
// ("show me the heat map", "open Aarav's profile", "make a practice set") through the `focus` prop.

const CAT_LABEL = { likely_benefit: 'Likely to benefit', already_understands: 'Already understand', needs_individual: 'Need individual remediation', little_change: 'Little change expected' }

// "What happens if I spend 20 minutes revising fractions with the whole class?" — estimates from stored learner models.
function Simulator({ concepts, initial }) {
  const [form, setForm] = useState({ concept: 'm-frac-add', minutes: 20, scope: 'class' })
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { if (initial) setRes(initial) }, [initial])
  const run = async () => {
    setBusy(true); setError('')
    try { setRes(await api.post('/api/guru/teacher/simulate', { ...form, minutes: +form.minutes })) } catch (e) { setError(e.message) }
    setBusy(false)
  }
  return (
    <div className="card" id="t-simulator">
      <h3>Intervention simulator <small className="muted">“what happens if I…?”</small></h3>
      <div className="row wrap">
        <span>Spend</span>
        <input type="number" min={5} max={120} value={form.minutes} onChange={(e) => setForm({ ...form, minutes: e.target.value })} style={{ width: 70 }} />
        <span>minutes revising</span>
        <select value={form.concept} onChange={(e) => setForm({ ...form, concept: e.target.value })}>
          {concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <span>with</span>
        <select value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })}>
          <option value="class">the whole class</option><option value="support">the support group</option><option value="on-track">the on-track group</option>
        </select>
        <button onClick={run} disabled={busy}>{busy ? 'Simulating…' : 'Simulate'}</button>
      </div>
      {error && <p className="note bad">{error}</p>}
      {res && (
        <>
          <p className="note warn"><b>Estimate, not a guarantee.</b> {res.disclaimer}</p>
          <p>{res.summary}</p>
          <div className="grid four">
            {Object.entries(res.groups).map(([k, names]) => (
              <div key={k} className={`stat sim-${k}`}><b>{names.length}</b><small>{CAT_LABEL[k]}</small></div>
            ))}
          </div>
          {res.remaining_gaps.length > 0 && <p><b>Prerequisite gaps that would remain:</b> {res.remaining_gaps.map((g) => `${g.name.toLowerCase()} (${g.students.length})`).join('; ')}</p>}
          {res.alternative && <p className="note info">Alternative: {res.alternative.note}</p>}
          <table className="table">
            <thead><tr><th>Student</th><th>Now</th><th>After (likely range)</th><th>Group</th><th>Why</th></tr></thead>
            <tbody>{res.rows.map((r) => (
              <tr key={r.id}><td>{r.name}</td><td>{pct(r.before)}</td>
                <td><div className="sim-range"><i style={{ left: pct(r.low), width: `calc(${pct(r.high)} - ${pct(r.low)})` }} /><b style={{ left: pct(r.after) }} /></div>
                  <small>{pct(r.after)} ({pct(r.low)}–{pct(r.high)})</small></td>
                <td><small>{CAT_LABEL[r.category]}</small></td><td><small className="muted">{r.reason}</small></td></tr>
            ))}</tbody>
          </table>
        </>
      )}
    </div>
  )
}

const QUESTIONS = [
  'Which concepts are most students struggling with in Chapter 4?',
  'What misconceptions do you see?',
  'Which students need help with multiplying fractions?',
  'Is there a prerequisite gap?',
  'How is the class progressing?',
  'What happens if I spend the next 20 minutes revising fractions with the entire class?',
]

function Bars({ rows }) {
  const max = Math.max(1, ...rows.map((r) => r.attempted))
  return (
    <div className="t-bars">
      {rows.map((r) => (
        <div key={r.concept_id} className="t-bar-row">
          <span className="t-bar-label">{r.name}</span>
          <div className="t-bar-track">
            <div className="t-bar attempted" style={{ width: `${(r.attempted / max) * 100}%` }} />
            <div className="t-bar struggling" style={{ width: `${(r.struggling / max) * 100}%` }} />
          </div>
          <b className="t-bar-num">{r.struggling}<small className="muted"> / {r.attempted}</small></b>
        </div>
      ))}
      <div className="row legend"><span className="sw struggling" /> struggling <span className="sw attempted" /> attempted</div>
    </div>
  )
}

function Heatmap({ roster, concepts, onPick }) {
  const cols = concepts.slice().sort((a, b) => a.concept_id.localeCompare(b.concept_id))
  return (
    <div className="heat-wrap">
      <table className="heat">
        <thead><tr><th>Student</th>{cols.map((c) => <th key={c.concept_id} title={c.name}><span>{c.name}</span></th>)}<th>Group</th></tr></thead>
        <tbody>
          {roster.map((s) => (
            <tr key={s.id} onClick={() => onPick(s.id)}>
              <td className="name">{s.name}</td>
              {cols.map((c) => {
                const tried = s.attempts[c.concept_id] > 0
                const p = s.mastery[c.concept_id]
                const flag = s.confirmed.length && s.struggling.includes(c.concept_id)
                return <td key={c.concept_id} className={flag ? 'flag' : ''} title={tried ? `${c.name}: ${pct(p)}` : 'not attempted'}
                  style={{ background: tried ? masteryColor(p) : '#f3f0ea' }}>{tried ? Math.round(p * 100) : ''}</td>
              })}
              <td><span className={`g-group grp-${s.group}`}>{s.group}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function StudentDetail({ id, onClose }) {
  const [d, setD] = useState(null)
  const [ins, setIns] = useState(null)
  const [why, setWhy] = useState(null)
  const [prof, setProf] = useState(null)
  const [led, setLed] = useState(null)
  useEffect(() => {
    api.get(`/api/core/students/${id}/ledger`).then(setLed).catch(() => {})
    api.get(`/api/school/students/${id}/profile`).then(setProf).catch(() => {})
    api.get(`/api/guru/teacher/students/${id}`).then(setD)
    api.get(`/api/guru/teacher/students/${id}/insight`).then(setIns).catch(() => {})
  }, [id])
  if (!d) return null
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <div className="row"><h2 className="grow">{d.student.name}</h2><button className="ghost small" onClick={onClose}>Close</button></div>
        {prof && (
          <>
            <p className="note info">{prof.text}</p>
            <div className="row wrap small">
              <span className="tag">study this week: {prof.study_time.minutes} min</span>
              {prof.attendance.rate != null && <span className="tag">attendance {Math.round(prof.attendance.rate * 100)}%</span>}
              <span className="tag">support: {prof.risk.level}</span>
              <span className="tag">{prof.homework.filter((h) => h.overdue).length} overdue</span>
            </div>
            {prof.risk.reasons.length > 0 && <ul className="small">{prof.risk.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
            {led && (<>
              <h4>Evidence ledger <small className="muted">demonstrated · difficulty · suspected (not verified) · not assessed</small></h4>
              <div className="row wrap">{led.standing.filter((s) => s.standing !== 'not assessed').map((s) => (
                <span key={s.concept_id} className={`tag ledger-${s.standing.split(' ')[0]}`} title={s.latest || ''}>{s.name}: {s.standing}</span>
              ))}</div>
              {led.entries.slice(0, 5).map((e, i) => <p key={i} className="small muted">{e.date} · {e.observation}</p>)}
            </>)}
            <h4>Learning signals by topic</h4>
            <table className="table"><thead><tr><th>Topic</th><th>Accuracy</th><th>Procedure</th><th>Concept</th><th>Retention</th><th>Resp. time</th><th>Hints</th></tr></thead>
              <tbody>{prof.signals.map((x) => (
                <tr key={x.concept_id}><td>{x.name}{x.repeated_mistakes.length > 0 && <><br /><small className="bad-text">{x.repeated_mistakes[0]}</small></>}</td>
                  {[x.accuracy, x.procedural, x.conceptual, x.retention].map((v, i) => <td key={i}>{v == null ? '—' : `${Math.round(v * 100)}%`}</td>)}
                  <td>{x.response_time_s == null ? '—' : `${x.response_time_s}s`}</td><td>{x.hint_dependency == null ? '—' : `${Math.round(x.hint_dependency * 100)}%`}</td></tr>
              ))}</tbody></table>
          </>
        )}
        {ins && (
          <>
            <h4>Learning DNA</h4>
            {ins.dna.insights.length === 0 && <p className="muted">Not enough evidence yet.</p>}
            {ins.dna.insights.map((x, i) => <p key={i} className="small">• {x}</p>)}
            <h4>Why is this student struggling?</h4>
            <div className="row wrap">{ins.twin.nodes.filter((n) => n.attempts > 0 && n.state !== 'understood').map((n) => (
              <button key={n.id} className="ghost small" onClick={() => api.get(`/api/guru/students/${id}/twin/why/${n.id}`).then(setWhy)}>{n.name}</button>
            ))}</div>
            {why && <p className="note info">{why.summary} <small className="muted">{why.note}</small></p>}
            {ins.twin.predictions.slice(0, 2).map((p) => <p key={p.concept_id} className="small muted">Predicted difficulty: {p.name}, because {p.reason}.</p>)}
          </>
        )}
        <h4>Misconception profile</h4>
        {d.profile.length === 0 && <p className="muted">Nothing beyond the starting assumption.</p>}
        {d.profile.map((p) => (
          <div key={p.misconception_id} className="g-hyp">
            <div className="row"><b className="grow">{p.name}</b><span className={`g-status s-${p.status}`}>{p.status.replace('_', ' ')}</span></div>
            <small className="muted">{p.concept} · P = {p.posterior.toFixed(2)} · {p.items} item(s) · {p.probes} follow-up(s)</small>
            {p.utterances.length > 0 && <div className="quotes">{p.utterances.map((u, i) => <q key={i}>{u}</q>)}</div>}
          </div>
        ))}
        <h4>Recent conversation</h4>
        <div className="transcript">
          {d.turns.map((t, i) => <p key={i} className={t.role}><b>{t.role === 'guru' ? 'Guru' : 'Student'}:</b> {t.text}</p>)}
        </div>
      </div>
    </div>
  )
}

export default function Teacher({ agent, focus }) {
  const [ov, setOv] = useState(null)
  const [cur, setCur] = useState(null)
  const [q, setQ] = useState('')
  const [answer, setAnswer] = useState(null)
  const [busy, setBusy] = useState('')
  const [pick, setPick] = useState(null)
  const [practice, setPractice] = useState(null)
  const [pForm, setPForm] = useState({ concept: 'm-frac-mul', group: 'support', context: 'neutral', lang: 'en' })
  const [oral, setOral] = useState(null)
  const [sources, setSources] = useState([])
  const [upload, setUpload] = useState({ title: '', concepts: [] })
  const [error, setError] = useState('')
  const [sim, setSim] = useState(null)

  const refresh = useCallback(() => {
    api.get('/api/guru/teacher/overview').then(setOv).catch((e) => setError(e.message))
    api.get('/api/guru/teacher/sources').then(setSources).catch(() => {})
  }, [])
  useEffect(() => { refresh(); api.get('/api/guru/curriculum').then(setCur) }, [refresh])

  // questions go through the same voice brain as speech, so typed and spoken questions behave identically
  const ask = (question) => { if (question.trim()) { agent.send(question); setQ('') } }
  const lastAgent = [...(agent?.turns || [])].reverse().find((t) => t.who === 'agent' && t.res)
  useEffect(() => { if (lastAgent) setAnswer({ question: '', answer: lastAgent.text, ...lastAgent.res }) }, [lastAgent])  // eslint-disable-line react-hooks/exhaustive-deps

  // voice-driven navigation inside the studio
  useEffect(() => {
    if (!focus) return
    const go = (id) => setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 150)
    if (focus.view === 'student' && focus.id) setPick(focus.id)
    if (focus.view === 'heatmap') go('t-heatmap')
    if (focus.view === 'misconceptions') go('t-misconceptions')
    if (focus.data?.practice) { setPractice(focus.data.practice); setOral(null); go('t-practice') }
    if (focus.data?.simulation) { setSim(focus.data.simulation); go('t-simulator') }
    if (focus.data?.oral) { setOral(focus.data.oral); setPractice(null); go('t-practice') }
    if (focus.data?.demo_job) {
      const poll = async () => {
        const j = await api.get(`/api/guru/teacher/jobs/${focus.data.demo_job}`)
        if (j.status === 'done') { setBusy(''); refresh() } else { setBusy(`seed ${j.done}/${j.total}`); setTimeout(poll, 1000) }
      }
      poll()
    }
  }, [focus])  // eslint-disable-line react-hooks/exhaustive-deps
  const seed = async () => {
    if (busy) return
    setBusy('seed'); setError('')
    try {
      const { job_id } = await api.post('/api/guru/teacher/demo-class?n=42')
      let misses = 0
      const poll = async () => {
        try {
          const j = await api.get(`/api/guru/teacher/jobs/${job_id}`)
          if (j.status === 'done') { setBusy(''); refresh() }
          else if (j.status === 'failed' || j.status === 'unknown') { setBusy(''); setError(`Demo class failed: ${j.error || 'the job stopped'}`); refresh() }
          else { setBusy(`seed ${j.done}/${j.total}`); setTimeout(poll, 800) }
        } catch (e) {                                  // a network blip: retry a few times, then give the button back
          if (++misses < 5) setTimeout(poll, 1500); else { setBusy(''); setError(e.message) }
        }
      }
      poll()
    } catch (e) { setBusy(''); setError(e.message) }
  }
  const unseed = async () => { try { await api.del('/api/guru/teacher/demo-class'); refresh() } catch (e) { setError(e.message) } }
  const makePractice = async () => setPractice(await api.post('/api/guru/teacher/practice', { ...pForm, n: 5 }))
  const makeOral = async () => setOral(await api.get(`/api/guru/teacher/oral/${pForm.concept}?lang=${pForm.lang}`))
  const doUpload = async (e) => {
    e.preventDefault()
    const file = e.target.elements.file.files[0]
    if (!file) return
    const form = new FormData()
    form.append('file', file); form.append('title', upload.title || file.name); form.append('concept_ids', upload.concepts.join(','))
    setBusy('upload'); setError('')
    try { await api.upload('/api/guru/teacher/upload', form); refresh() } catch (err) { setError(err.message) }
    setBusy('')
  }

  const concepts = cur?.concepts || []
  return (
    <div className="page teacher">
      <h1>Teacher Studio</h1>
      <p className="lead">See how your class thinks, not only what it scored. Misconceptions appear here only after Guru has
        confirmed them with a follow-up question; every number is computed from students' recorded answers.</p>

      <div className="card ask-card">
        <h3>Ask about your class <small className="muted">or just say it, from any screen</small></h3>
        <div className="row">
          <input className="grow" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Which concepts are most students struggling with?"
            onKeyDown={(e) => e.key === 'Enter' && ask(q)} />
          <button onClick={() => ask(q)} disabled={agent?.state === 'thinking'}>Ask</button>
        </div>
        <div className="row wrap">{QUESTIONS.map((x) => <button key={x} className="ghost small" onClick={() => { setQ(x); ask(x) }}>{x}</button>)}</div>
        {answer && (
          <div className="t-answer">
            <p>{answer.answer}</p>
          </div>
        )}
      </div>
      {error && <p className="note bad">{error}</p>}

      <div className="row wrap">
        <button className="ghost" onClick={seed} disabled={!!busy}>{busy.startsWith('seed') ? `Simulating class… ${busy.slice(5)}` : 'Load a demo class (simulated students)'}</button>
        {ov?.demo && <button className="ghost" onClick={unseed}>Remove demo students</button>}
        <button className="ghost" onClick={refresh}>Refresh</button>
      </div>
      {ov?.demo && <p className="note warn">Demo data: the students marked “(demo)” are simulated, with known misconceptions, to show the studio. They are not learner measurements.</p>}

      {ov && ov.students > 0 ? (
        <>
          <div className="grid four">
            <div className="stat"><b>{ov.students}</b><small>students with Guru lessons</small></div>
            <div className="stat"><b>{ov.misconceptions.reduce((a, m) => a + m.confirmed, 0)}</b><small>confirmed misconceptions</small></div>
            <div className="stat"><b>{ov.groups.support.length}</b><small>students needing support</small></div>
            <div className="stat"><b>{ov.alerts.length}</b><small>persisted after remediation</small></div>
          </div>

          <div className="grid two">
            <div className="card">
              <h3>Where the class struggles</h3>
              <Bars rows={ov.concepts.filter((c) => c.attempted > 0)} />
            </div>
            <div className="card">
              <h3>Prerequisite gaps</h3>
              {ov.gaps.length === 0 && <p className="muted">No prerequisite gap stands out yet.</p>}
              {ov.gaps.slice(0, 5).map((g, i) => (
                <p key={i}><b>{g.students}</b> struggling with <b>{g.concept.toLowerCase()}</b> are weak in <b>{g.prerequisite.toLowerCase()}</b></p>
              ))}
              <h4>Groups for differentiated work</h4>
              {Object.entries(ov.groups).map(([g, names]) => (
                <div key={g} className="t-group"><span className={`g-group grp-${g}`}>{g}</span> <small>{names.length}: {names.slice(0, 8).join(', ')}{names.length > 8 ? '…' : ''}</small></div>
              ))}
            </div>
          </div>

          <div className="card" id="t-misconceptions">
            <h3>Misconceptions across the class</h3>
            <table className="table">
              <thead><tr><th>Misconception</th><th>Type</th><th>Confirmed</th><th>Suspected</th><th>What students said</th><th>Suggested activity</th></tr></thead>
              <tbody>
                {ov.misconceptions.map((m) => (
                  <tr key={m.misconception_id}>
                    <td><b>{m.name}</b><br /><small className="muted">{m.concept} · {m.belief}</small></td>
                    <td><small>{m.category}</small></td>
                    <td><b className="bad-text">{m.confirmed}</b></td>
                    <td>{m.suspected}</td>
                    <td className="quotes">{m.evidence.map((e, i) => <div key={i}><small>{e.student}:</small> <q>{e.said}</q></div>)}</td>
                    <td><small>{m.activity}</small></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card" id="t-heatmap">
            <h3>Class mastery <small className="muted">click a student for their profile and transcript</small></h3>
            <Heatmap roster={ov.roster} concepts={ov.concepts} onPick={setPick} />
          </div>

          {ov.alerts.length > 0 && (
            <div className="card">
              <h3>Needs your attention</h3>
              {ov.alerts.slice(0, 10).map((a) => <p key={a.id}><b>{a.name}</b>: {a.note}</p>)}
            </div>
          )}
        </>
      ) : <div className="card"><p className="muted">No student has had a Guru lesson yet. Start one on the Guru page, or load the demo class.</p></div>}

      {ov && ov.students > 0 && <Simulator concepts={concepts} initial={sim} />}

      <div className="grid two">
        <div className="card" id="t-practice">
          <h3>Differentiated practice and oral tests</h3>
          <div className="row wrap">
            <select value={pForm.concept} onChange={(e) => setPForm({ ...pForm, concept: e.target.value })}>
              {concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <select value={pForm.group} onChange={(e) => setPForm({ ...pForm, group: e.target.value })}>
              <option value="support">Support</option><option value="on-track">On track</option><option value="extend">Extend</option>
            </select>
            <select value={pForm.context} onChange={(e) => setPForm({ ...pForm, context: e.target.value })}>
              {Object.entries(cur?.contexts || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select value={pForm.lang} onChange={(e) => setPForm({ ...pForm, lang: e.target.value })}>
              <option value="en">English</option><option value="hinglish">Hinglish</option>
            </select>
          </div>
          <div className="row"><button onClick={makePractice}>Practice set</button><button className="ghost" onClick={makeOral}>Oral assessment</button></div>
          {practice && (
            <ol className="t-items">
              {practice.items.map((it, i) => <li key={i}>{it.question}<br /><small className="muted">Answer {it.answer} · {it.solution}</small>
                {it.catches.length > 0 && <><br /><small>Catches: {it.catches.join('; ')}</small></>}</li>)}
            </ol>
          )}
          {oral && (
            <table className="table">
              <thead><tr><th>Ask aloud</th><th>Answer</th><th>If the student says</th><th>It suggests</th></tr></thead>
              <tbody>{oral.map((o, i) => <tr key={i}><td>{o.question}</td><td>{o.answer}</td><td>{o.if_student_says}</td><td><small>{o.that_means}</small></td></tr>)}</tbody>
            </table>
          )}
          <p className="muted small">Answer keys are computed by code from the problem's numbers, never written by a model.</p>
        </div>
        <div className="card">
          <h3>Teaching material</h3>
          <p className="muted">Upload a chapter (for example the NCERT PDF). Guru quotes it, with the page, when it teaches, and
            labels everything else as an illustrative example.</p>
          <form onSubmit={doUpload} className="grid">
            <input name="file" type="file" accept="application/pdf" />
            <input placeholder="Title, e.g. Class 7 Ch 2 Fractions and Decimals" value={upload.title} onChange={(e) => setUpload({ ...upload, title: e.target.value })} />
            <div className="row wrap">{concepts.filter((c) => c.id !== 'm-arith').map((c) => (
              <label key={c.id} className="check-row"><input type="checkbox" checked={upload.concepts.includes(c.id)}
                onChange={(e) => setUpload({ ...upload, concepts: e.target.checked ? [...upload.concepts, c.id] : upload.concepts.filter((x) => x !== c.id) })} />
                <small>{c.name}</small></label>
            ))}</div>
            <button disabled={busy === 'upload'}>{busy === 'upload' ? 'Reading the chapter…' : 'Upload chapter'}</button>
          </form>
          {sources.map((s) => <p key={s.id}><b>{s.title}</b> <small className="muted">{s.units} citable passages</small></p>)}
        </div>
      </div>

      {pick && <StudentDetail id={pick} onClose={() => setPick(null)} />}
    </div>
  )
}
