import React, { useCallback, useEffect, useState } from 'react'
import { api, useAction, pct } from '../api.js'
import Visual from '../Visuals.jsx'

// Teacher Copilot: recommendations (not just charts), participation, teaching effectiveness, a lesson planner that uses
// the class's mastery, weekly report, parent update drafts (sent only after review), revision drafts, outcome
// analytics, a Bloom-level question bank with quality checks, chapter materials, peer pairs and the learning-path
// compiler. Every panel can also be reached by voice ("kal ke liye fractions ka lesson plan banao", "weekly report",
// "parents ko update bhejo", "fractions ke liye pairs banao", "are students actually learning?").

const METRIC_LABEL = { mastery_improvement: 'Mastery improvement', delayed_retention: 'Retention after time away', transfer: 'Transfer to new settings',
  misconception_resolution: 'Misconceptions corrected', independence: 'Fewer hints needed', recovery: 'Recovery of students who started behind', participation_equity: 'Participation equity' }

function Plan({ plan, speak }) {
  return (
    <div className="lesson-plan">
      <h3>{plan.title}</h3>
      <p className="small"><b>Objectives:</b> {plan.objectives.join(' · ')}</p>
      <p className="small"><b>Prior knowledge:</b> {plan.prior_knowledge.map((p) => `${p.concept}${p.weak_students ? ` (${p.weak_students} of ${plan.class.students} weak)` : ''}`).join(', ') || '—'}</p>
      {plan.sections.map((s, i) => (
        <div key={i} className="lp-section">
          <div className="row"><b className="grow">{s.minutes} min · {s.title}</b>{s.do && <button className="ghost small" onClick={() => speak(s.do)}>🔊</button>}</div>
          {s.do && <p className="small">{s.do}</p>}
          {s.if && <p className="small muted">If: {s.if}</p>}
          {s.visuals && <div className="row wrap">{s.visuals.slice(0, 3).map((v, k) => <Visual key={k} v={v} />)}</div>}
          {s.questions && <ul className="small">{s.questions.map((q, k) => <li key={k}>{q.level ? <b>{q.level}: </b> : null}{q.q}{q.a ? <span className="muted"> → {q.a}</span> : null}</li>)}</ul>}
        </div>
      ))}
      <p className="small"><b>If students struggle:</b></p><ul className="small">{plan.if_students_struggle.map((x, i) => <li key={i}>{x}</li>)}</ul>
      <p className="muted small">{plan.note}</p>
    </div>
  )
}

export default function Copilot({ user, agent, focus, refreshKey }) {
  const [classes, setClasses] = useState([])
  const [cid, setCid] = useState('')
  const [cp, setCp] = useState(null)
  const [concepts, setConcepts] = useState([])
  const [form, setForm] = useState({ concept: 'm-frac-add', minutes: 40, resources: ['blackboard'] })
  const [plan, setPlan] = useState(null)
  const [drafts, setDrafts] = useState(null)
  const [revDraft, setRevDraft] = useState(null)
  const [qconcept, setQconcept] = useState('m-pct')
  const [ladder, setLadder] = useState(null)
  const [mat, setMat] = useState(null)
  const [pairs, setPairs] = useState(null)
  const [cal, setCal] = useState([])
  const [msg, setMsg] = useState('')
  const act = useAction()
  const speak = (t) => agent?.speak?.({ say: t, lang: user.language === 'en' ? 'en' : 'hinglish' })
  useEffect(() => {
    api.get(`/api/school/classes?teacher_id=${user.id}`).then((r) => { setClasses(r); if (r[0]) setCid(r[0].id) })
    api.get('/api/guru/curriculum').then((c) => setConcepts(c.concepts.filter((x) => x.id !== 'm-arith')))
    api.get('/api/core/calibration').then(setCal).catch(() => {})
  }, [user.id])
  const load = useCallback(() => { if (cid) api.get(`/api/core/classes/${cid}/copilot`).then(setCp).catch((e) => act.setError(e.message)) }, [cid])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load() }, [load, refreshKey])
  useEffect(() => {
    if (focus?.data?.lesson_plan) setPlan(focus.data.lesson_plan)
    if (focus?.data?.pairs) setPairs(focus.data.pairs)
  }, [focus])
  // the concept is passed in, never read from a closure scheduled before setForm took effect (that planned the old concept)
  const makePlan = (concept) => act.run('plan', async () => {
    const f = { ...form, ...(concept ? { concept } : {}) }
    if (concept) setForm(f)
    setPlan(await api.post('/api/core/lesson-plan', { ...f, minutes: +f.minutes, class_id: cid || null }))
  })
  const loadDrafts = () => act.run('drafts', async () => setDrafts(await api.get(`/api/core/classes/${cid}/parent-drafts`)))
  const sendDrafts = () => act.run('send', async () => {
    const r = await api.post('/api/core/parent-drafts/send', { drafts: drafts.filter((d) => d.can_send && !d.skip), teacher_id: user.id })
    setMsg(`Sent to ${r.sent} parents.`); setDrafts(null); load()
  })
  const makeRevision = () => act.run('revision', async () => setRevDraft(await api.post(`/api/core/classes/${cid}/revision-drafts?teacher_id=${user.id}`)))
  const publishRevision = () => act.run('publish', async () => {
    await api.post(`/api/school/assignments/${revDraft.assignment.id}/publish`); setMsg('Revision published.'); setRevDraft(null); load()
  })
  const loadLadder = (c) => act.run('ladder', async () => setLadder(await api.get(`/api/core/questions/${c || qconcept}`)))
  const loadMaterials = (c) => act.run('materials', async () => { if (c) setQconcept(c); setMat(await api.get(`/api/core/materials/${c || qconcept}`)) })
  const loadPairs = () => act.run('pairs', async () => setPairs(await api.get(`/api/core/classes/${cid}/pairs/${qconcept}`)))
  useEffect(() => agent?.registerActions?.([
    { id: 'cp_lesson_plan', label: 'Make a lesson plan', keywords: ['lesson', 'plan'], run: (a) => { const k = concepts.find((x) => (a || '').toLowerCase().includes(x.name.toLowerCase().split(' ')[0])); makePlan(k?.id) } },
    { id: 'cp_parent_drafts', label: 'Draft progress updates for parents', keywords: ['parent', 'updates', 'drafts', 'messages'], run: loadDrafts },
    { id: 'cp_revision', label: 'Draft revision homework for fading topics', keywords: ['revision', 'homework', 'fading', 'draft'], run: makeRevision },
    { id: 'cp_questions', label: 'Show the question ladder for a concept', keywords: ['questions', 'bloom', 'ladder', 'bank'], run: () => loadLadder() },
    { id: 'cp_materials', label: 'Generate chapter learning materials', keywords: ['materials', 'notes', 'flashcards', 'worksheet', 'revision', 'sheet'], run: () => loadMaterials() },
    { id: 'cp_pairs', label: 'Pair students for peer learning', keywords: ['pair', 'pairs', 'peer', 'groups'], run: loadPairs },
  ]), [agent, cid, concepts, form, qconcept, drafts, revDraft])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="page copilot">
      <h1>Teacher Copilot</h1>
      <p className="lead">Recommendations from your class's evidence, a lesson planner, reports and drafts. Nothing is sent or published until you confirm.
        Ask by voice: “kal ke liye fractions ka 40 minute ka lesson plan banao”, “weekly report”, “are students actually learning?”</p>
      {msg && <p className="note info">{msg}</p>}
      {act.error && <p className="note bad" role="alert">{act.error}</p>}
      <div className="row"><select value={cid} onChange={(e) => setCid(e.target.value)}>{classes.length === 0 && <option value="">No classes yet</option>}{classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>

      {cp && (
        <>
          <div className="card">
            <h3>Recommendations</h3>
            {cp.recommendations.length === 0 && <p className="muted">Nothing stands out; the class is on track.</p>}
            {cp.recommendations.map((r, i) => (
              <div key={i} className="t-iv"><p><b>{r.text}</b></p><small className="muted">{(r.students || []).slice(0, 10).join(', ')}</small>
                <div className="row">{r.actions?.map((a, k) => <button key={k} className="ghost small" disabled={!!act.busy} onClick={() => (a.kind === 'lesson_plan' ? makePlan(a.concept_id) : loadMaterials(a.concept_id))}>
                  {a.kind === 'lesson_plan' ? 'Plan a re-teach' : 'Support worksheet'}</button>)}</div></div>
            ))}
          </div>
          <div className="grid three">
            <div className="card"><h3>This week</h3><p className="small">{cp.weekly.summary}</p>
              {cp.weekly.check_in.map((s) => <p key={s.name} className="small">Check in with <b>{s.name}</b>: {s.signals.join('; ')}</p>)}</div>
            <div className="card"><h3>Participation <small className="muted">last 2 weeks</small></h3>
              <p className="small">{cp.participation.answered_in_class} of {cp.participation.students} answered in {cp.participation.sessions} class session(s).</p>
              {cp.participation.not_participated.length > 0 && <p className="small">Not yet heard from: {cp.participation.not_participated.slice(0, 12).join(', ')}</p>}
              {cp.participation.note && <p className="small muted">{cp.participation.note}</p>}</div>
            <div className="card"><h3>What worked</h3>
              {cp.effectiveness.lessons.slice(0, 4).map((l, i) => <p key={i} className="small">{l.date} {l.concept}: {pct(l.before)} → {pct(l.after)} ({l.students} students)</p>)}
              {cp.effectiveness.explanation_styles.slice(0, 3).map((s) => <p key={s.style} className="small muted">{s.label}: {s.successes}/{s.trials} next questions right</p>)}
              <p className="small muted">{cp.effectiveness.note}</p></div>
          </div>
          <div className="card">
            <h3>Are students actually learning? <small className="muted">outcomes, not screen time</small></h3>
            <div className="grid four">{Object.entries(cp.outcomes.metrics || {}).map(([k, m]) => (
              <div key={k} className="stat"><b>{m.value == null ? '—' : k === 'participation_equity' ? m.value : pct(m.value)}</b><small>{METRIC_LABEL[k]}</small></div>
            ))}</div>
            <p className="muted small">{cp.outcomes.note}</p>
          </div>
        </>
      )}

      <div className="grid two">
        <div className="card">
          <h3>Lesson planner</h3>
          <div className="row wrap">
            <select value={form.concept} onChange={(e) => setForm({ ...form, concept: e.target.value })}>{concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            <input type="number" style={{ width: 70 }} value={form.minutes} onChange={(e) => setForm({ ...form, minutes: e.target.value })} /><span className="small">min</span>
            {['blackboard', 'projector', 'tablets', 'phone'].map((r) => (
              <label key={r} className="check-row"><input type="checkbox" checked={form.resources.includes(r)} onChange={(e) => setForm({ ...form, resources: e.target.checked ? [...form.resources, r] : form.resources.filter((x) => x !== r) })} /><small>{r}</small></label>
            ))}
            <button onClick={() => makePlan()} disabled={act.busy === 'plan'}>{act.busy === 'plan' ? 'Planning…' : 'Plan the lesson'}</button>
          </div>
          {plan && <Plan plan={plan} speak={speak} />}
        </div>
        <div className="card">
          <h3>Drafts for your review</h3>
          <div className="row"><button className="ghost" onClick={loadDrafts} disabled={!cid || act.busy === 'drafts'}>Parent updates</button><button className="ghost" onClick={makeRevision} disabled={!cid || act.busy === 'revision'}>Revision homework</button></div>
          {drafts && drafts.length === 0 && <p className="muted small">No students in this class yet, so there is nothing to send.</p>}
          {drafts && drafts.length > 0 && (<>
            {drafts.map((d, i) => (
              <div key={d.student_id} className="hw-row"><b>{d.name}</b> {!d.can_send && <small className="muted">(no parent linked)</small>}
                <textarea rows={2} value={d.text} onChange={(e) => setDrafts(drafts.map((x, k) => (k === i ? { ...x, text: e.target.value } : x)))} />
                <label className="check-row"><input type="checkbox" checked={!d.skip} onChange={(e) => setDrafts(drafts.map((x, k) => (k === i ? { ...x, skip: !e.target.checked } : x)))} /><small>send</small></label></div>
            ))}
            <button onClick={sendDrafts} disabled={act.busy === 'send' || !drafts.some((d) => d.can_send && !d.skip)}>{act.busy === 'send' ? 'Sending…' : 'Send the checked updates'}</button>
          </>)}
          {revDraft && (<p className="small">{revDraft.message} {revDraft.assignment && <><b>{revDraft.assignment.title}</b> ({revDraft.assignment.items} questions) <button className="small" onClick={publishRevision} disabled={act.busy === 'publish'}>{act.busy === 'publish' ? 'Publishing…' : 'Publish'}</button></>}</p>)}
        </div>
      </div>

      <div className="card">
        <h3>Questions, materials and peer learning</h3>
        <div className="row wrap">
          <select value={qconcept} onChange={(e) => setQconcept(e.target.value)}>{concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <button className="ghost" onClick={() => loadLadder()} disabled={act.busy === 'ladder'}>Question ladder (Bloom)</button>
          <button className="ghost" onClick={() => loadMaterials()} disabled={act.busy === 'materials'}>Chapter materials</button>
          <button className="ghost" onClick={loadPairs} disabled={!cid || act.busy === 'pairs'}>Peer pairs</button>
        </div>
        {ladder && (
          <table className="table"><thead><tr><th>Level</th><th>Question</th><th>Expected</th><th>Common wrong answers</th><th>QA</th></tr></thead>
            <tbody>{ladder.map((q) => (
              <tr key={q.bloom_level}><td><b>{q.bloom_level}</b> {q.cognitive_skill}</td><td>{q.question}</td><td><small>{q.expected}</small></td>
                <td><small>{q.common_wrong_answers.map((w) => `${w.answer} (${w.misconception})`).join('; ') || '—'}</small></td>
                <td>{q.qa.passed ? '✓' : <small className="bad-text">{q.qa.failed.join(', ')}</small>}</td></tr>
            ))}</tbody></table>
        )}
        {mat && (
          <div className="materials">
            <p className="small"><b>Simplified:</b> {mat.simplified}</p>
            <p className="small"><b>Summary:</b> {mat.summary.steps.join(' ')}</p>
            <p className="small"><b>Flashcards:</b> {mat.flashcards.map((f) => `${f.front} → ${f.back}`).join(' | ')}</p>
            {Object.entries(mat.worksheets).map(([lvl, items]) => <p key={lvl} className="small"><b>{lvl}:</b> {items.map((x) => x.question).slice(0, 3).join(' · ')}</p>)}
            <p className="small"><b>Real life:</b> {mat.real_life.map((x) => `${x.setting}: ${x.problem}`).join(' · ')}</p>
            <p className="small"><b>Revision sheet:</b> {mat.revision_sheet.remember} Avoid: {mat.revision_sheet.avoid.join(', ')}</p>
            <p className="small muted">Quality checks: {mat.qa.passed ? 'all passed' : `held back: ${mat.qa.failed.join(', ')}`}</p>
          </div>
        )}
        {pairs && <div>{pairs.groups.map((g, i) => <p key={i} className="small"><b>{g.explainer.name}</b> ({pct(g.explainer.mastery)}) explains to {g.partners.map((p) => `${p.name} (${pct(p.mastery)})`).join(', ')}</p>)}
          <p className="muted small">{pairs.note}</p></div>}
        {cal.filter((c) => c.flag !== 'ok').length > 0 && <p className="small muted">Difficulty check: {cal.filter((c) => c.flag !== 'ok').map((c) => `${c.name} level ${c.difficulty} looks ${c.flag}`).join('; ')}</p>}
      </div>
    </div>
  )
}
