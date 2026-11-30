import React, { useCallback, useEffect, useState } from 'react'
import { api, pct, useAction } from '../api.js'
import { Metric, PageHeader, Tabs, niceDate } from '../components/ui.jsx'

// Classroom management: classes and sections, rosters (bulk onboarding), attendance, learning content, homework and
// quizzes (draft -> review -> publish -> submissions -> grading), exams, and the intervention list. Everything here can
// also be done by voice ("Create Class 8 Maths section B and add these students", "Diya absent hai", "Give homework on
// percentages due Friday", "Which students need intervention?").

const KINDS = ['notes', 'textbook', 'slides', 'video', 'audio', 'homework', 'worksheet', 'question_bank']
const fmtDate = (t) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }) : '—')

function Trend({ points }) {
  const pts = points.filter((p) => p.accuracy != null)
  if (pts.length < 2) return <p className="muted small">Progress over time appears after a couple of weeks of activity.</p>
  const w = 360, h = 70
  const x = (i) => 6 + (i / (points.length - 1)) * (w - 12)
  const y = (v) => h - 6 - v * (h - 12)
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="trend" role="img" aria-label="Class accuracy per week">
      <polyline fill="none" points={points.map((p, i) => (p.accuracy == null ? null : `${x(i)},${y(p.accuracy)}`)).filter(Boolean).join(' ')} />
      <text x={6} y={12}>{pct(pts[0].accuracy)}</text><text x={w - 6} y={12} textAnchor="end">{pct(pts.at(-1).accuracy)}</text>
    </svg>
  )
}

function AssignmentEditor({ id, onClose, onChanged }) {
  const [a, setA] = useState(null)
  const [sub, setSub] = useState('')
  const load = useCallback(() => api.get(`/api/school/assignments/${id}`).then(setA), [id])
  useEffect(() => { load() }, [load])
  const ed = useAction()          // publish / grade / edit: errors shown, a double click never publishes or grades twice
  if (!a) return null
  const remove = (i) => ed.run(`rm${i}`, async () => { await api.patch(`/api/school/assignments/${id}`, { remove: [i] }); load() })
  const addSub = () => ed.run('sub', async () => { if (sub.trim()) { await api.patch(`/api/school/assignments/${id}`, { add_subjective: [{ prompt: sub }] }); setSub(''); load() } })
  const publish = () => ed.run('publish', async () => { await api.post(`/api/school/assignments/${id}/publish`); load(); onChanged() })
  const grade = (sid, idx, score) => ed.run(`g${sid}:${idx}`, async () => { await api.post(`/api/school/assignments/${id}/review/${sid}`, { scores: { [idx]: score } }); load(); onChanged() })
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()}>
        <div className="row"><h2 className="grow">{a.title}</h2><span className="tag">{a.status}</span><button className="ghost small" onClick={onClose}>Close</button></div>
        <p className="muted small">{a.class_name} · due {fmtDate(a.due)} · {a.concepts.join(', ')}</p>
        {ed.error && <p className="note bad small" role="alert">{ed.error}</p>}
        <ol className="t-items">
          {a.items.map((it, i) => (
            <li key={i}>
              <div className="row"><span className="grow">{it.text}</span>{a.status === 'draft' && <button className="ghost small" onClick={() => remove(i)}>Remove</button>}</div>
              {it.options?.length > 0 && <small className="muted">{it.options.map((o, k) => `${'ABCD'[k]}. ${o}`).join('  ')}</small>}
              {it.answer && <small className="muted"> Answer {it.answer}{it.solution ? ` · ${it.solution}` : ''}</small>}
              {it.type === 'subjective' && <small className="muted"> Written answer · reviewed by you</small>}
              {it.catches?.length > 0 && <><br /><small>Catches: {it.catches.join('; ')}</small></>}
            </li>
          ))}
        </ol>
        {a.status === 'draft' && (
          <div className="row">
            <input className="grow" value={sub} onChange={(e) => setSub(e.target.value)} placeholder="Add a written question (teacher-reviewed)" />
            <button className="ghost" onClick={addSub}>Add</button>
            <button onClick={publish} disabled={!a.items.length || ed.busy === 'publish'}>{ed.busy === 'publish' ? 'Publishing…' : 'Publish to class'}</button>
          </div>
        )}
        {a.status === 'published' && (
          <>
            <h4>Submissions</h4>
            <table className="table">
              <thead><tr><th>Student</th><th>Status</th><th>Score</th><th>Written answers to review</th></tr></thead>
              <tbody>{a.submissions.map((s) => (
                <tr key={s.student_id}>
                  <td>{s.name}</td><td><small>{s.status.replace('_', ' ')}</small></td><td>{s.score == null ? '—' : pct(s.score)}</td>
                  <td>{Object.entries(s.results).filter(([, r]) => r.score == null).map(([idx, r]) => (
                    <div key={idx} className="small">
                      <q>{s.answers[idx]}</q>{r.suggested && <span className="muted"> · suggested {r.suggested.score}/{r.marks}: {r.suggested.feedback}</span>}
                      <div className="row">{[[1, 'Right'], [0.5, 'Partly'], [0, 'Wrong']].map(([v, l]) => <button key={l} className="ghost small" onClick={() => grade(s.student_id, idx, v)}>{l}</button>)}</div>
                    </div>
                  ))}</td>
                </tr>
              ))}</tbody>
            </table>
          </>
        )}
      </div>
    </div>
  )
}

// Parents who asked to be linked to a student without the school code: the teacher approves (or says "approve Meena")
function LinkRequests({ user, refreshKey }) {
  const [reqs, setReqs] = useState([])
  const [pick, setPick] = useState({})
  const load = () => api.get('/api/family/link-requests').then(setReqs).catch(() => setReqs([]))
  useEffect(() => { load() }, [refreshKey])  // eslint-disable-line react-hooks/exhaustive-deps
  const lr = useAction()
  if (!reqs.length) return null
  const decide = (r, approve) => lr.run(`lr${r.id}`, async () => {
    await api.post(`/api/family/link-requests/${r.id}`, { approve, teacher_id: user.id, student_id: pick[r.id] || r.candidates[0]?.id || null })
    load()
  })
  return (
    <div className="card">
      <h3>Parents waiting to be linked <small className="muted">they see nothing until you approve</small></h3>
      {lr.error && <p className="note bad small" role="alert">{lr.error}</p>}
      {reqs.map((r) => (
        <div key={r.id} className="row wrap hw-row">
          <span className="grow small"><b>{r.parent_name}</b> says their child is “{r.child_name}”</span>
          {r.candidates.length > 1
            ? <select value={pick[r.id] || ''} onChange={(e) => setPick({ ...pick, [r.id]: e.target.value })}><option value="">Which student?</option>{r.candidates.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            : <small className="muted">{r.candidates[0]?.name || 'no matching student'}</small>}
          <button className="small" disabled={!r.candidates.length || (r.candidates.length > 1 && !pick[r.id])} onClick={() => decide(r, true)}>Approve</button>
          <button className="ghost small" onClick={() => decide(r, false)}>Decline</button>
        </div>
      ))}
    </div>
  )
}

export default function Classroom({ user, curriculum, refreshKey, agent, focus }) {
  const [classes, setClasses] = useState([])
  const [cid, setCid] = useState(null)
  const [tab, setTab] = useState('students')            // the open class section
  // "mujhe content add karna hai": open this class's upload form (voice cannot pick the file: browsers need one tap)
  useEffect(() => {                                       // Home quick actions and voice open a section of a class
    if (!focus?.section) return
    if (focus.class_id) setCid(focus.class_id)
    if (['students', 'attendance', 'homework', 'content', 'insights'].includes(focus.section)) setTab(focus.section)
    if (focus.section !== 'content') return
    setTimeout(() => {
      document.getElementById('cl-material')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      document.querySelector('#cl-material input')?.focus()
    }, 300)
  }, [focus?.n])  // eslint-disable-line react-hooks/exhaustive-deps
  const [c, setC] = useState(null)
  const [cur, setCur] = useState(null)
  const [form, setForm] = useState({ grade: '8', subject: 'maths', section: '' })
  const [roster, setRoster] = useState('')
  const [att, setAtt] = useState({})
  const [hw, setHw] = useState({ title: '', concept: 'm-frac-add', n: 10, due: '', kind: 'homework', content: '' })
  const [up, setUp] = useState({ kind: 'textbook', title: '', chapter: '', url: '', concepts: [] })
  useEffect(() => { if (focus?.section === 'content' && focus.kind) setUp((u) => ({ ...u, kind: focus.kind })) }, [focus?.n])  // eslint-disable-line react-hooks/exhaustive-deps
  const [exam, setExam] = useState({ title: '', day: '' })
  const [editing, setEditing] = useState(null)
  const [interventions, setInterventions] = useState([])
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState('')

  const loadClasses = useCallback(() => api.get(`/api/school/classes?teacher_id=${user.id}`).then((r) => { setClasses(r); if (!cid && r[0]) setCid(r[0].id) }), [user.id, cid])
  const load = useCallback(() => {
    if (!cid) return
    api.get(`/api/school/classes/${cid}`).then((d) => {
      setC(d)
      setAtt(Object.fromEntries(d.attendance_today.rows.map((r) => [r.id, r.status || 'present'])))
    })
    api.get(`/api/school/interventions?class_id=${cid}`).then(setInterventions).catch(() => {})
  }, [cid])
  useEffect(() => { loadClasses(); api.get('/api/guru/curriculum').then(setCur) }, [loadClasses, refreshKey])
  useEffect(() => { load() }, [load, refreshKey])

  const flash = (t) => { setMsg(t); setTimeout(() => setMsg(''), 4000) }
  const guard = useAction()        // create / attendance / exams / interventions: one request at a time, errors shown
  useEffect(() => { if (guard.error) flash(guard.error) }, [guard.error])  // eslint-disable-line react-hooks/exhaustive-deps
  const createClass = () => guard.run('class', async () => { const r = await api.post('/api/school/classes', { ...form, teacher_id: user.id }); setCid(r.id); loadClasses(); flash(`Created ${r.name}`) })
  const importRoster = async () => {
    setBusy('roster')
    try { const r = await api.post(`/api/school/classes/${cid}/roster`, { text: roster, teacher_id: user.id }); setRoster(''); flash(`${r.created} new, ${r.existing} existing students enrolled; ${r.parents_linked} parents linked.`); load(); loadClasses() } catch (e) { flash(e.message) }
    setBusy('')
  }
  const readFile = (e) => { const f = e.target.files[0]; if (f) f.text().then(setRoster) }
  const saveAttendance = () => guard.run('attendance', async () => { await api.post(`/api/school/classes/${cid}/attendance`, { statuses: att, teacher_id: user.id }); flash('Attendance saved'); load() })
  const makeAssignment = async () => {
    setBusy('hw')
    const body = { title: hw.title || `${hw.kind[0].toUpperCase() + hw.kind.slice(1)}`, kind: hw.kind, n: +hw.n, teacher_id: user.id,
      due: hw.due ? new Date(`${hw.due}T23:59`).getTime() / 1000 : null,
      concept_ids: hw.content ? [] : [hw.concept], content_id: hw.content ? +hw.content : null }
    try { const a = await api.post(`/api/school/classes/${cid}/assignments`, body); setEditing(a.id); load() } catch (e) { flash(e.message) }
    setBusy('')
  }
  const upload = async (e) => {
    e.preventDefault()
    const f = new FormData()
    const file = e.target.elements.file.files[0]
    if (file) f.append('file', file)
    f.append('kind', up.kind); f.append('title', up.title || file?.name || up.url); f.append('chapter', up.chapter); f.append('url', up.url)
    f.append('concept_ids', up.concepts.join(',')); f.append('teacher_id', user.id)
    setBusy('upload')
    try { const r = await api.upload(`/api/school/classes/${cid}/content`, f); flash(r.status === 'processing' ? 'Uploaded; extracting topics and concepts…' : 'Uploaded'); load() } catch (err) { flash(err.message) }
    setBusy('')
  }
  const addExam = () => guard.run('exam', async () => { if (exam.title && exam.day) { await api.post(`/api/school/classes/${cid}/exams`, exam); setExam({ title: '', day: '' }); load() } })
  const act = (iv, action) => guard.run(`iv${iv.key}`, async () => {
    await api.post(`/api/school/interventions/${iv.key}`, { student_id: iv.student_id, action, teacher_id: user.id }); load()
  })

  const concepts = cur?.concepts || curriculum || []
  // voice: the main controls of this screen, so "save the attendance" or "upload the chapter" works however it is said
  useEffect(() => {
    if (!agent?.registerActions) return undefined
    const pulse = (sel) => { const el = document.querySelector(sel); if (el) { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.classList.add('pulse'); setTimeout(() => el.classList.remove('pulse'), 4000) } }
    return agent.registerActions([
      { id: 'save_attendance', label: "Save today's attendance", keywords: ['save', 'attendance', 'haziri'], run: () => saveAttendance() },
      { id: 'upload_material', label: 'Upload learning material (a chapter, notes, video)', keywords: ['upload', 'chapter', 'material', 'pdf', 'notes', 'video'],
        run: () => pulse('form input[name=file]') },
      { id: 'add_students', label: 'Add students in bulk from a list', keywords: ['add', 'students', 'list', 'roster', 'enrol'], run: () => pulse('.classroom textarea') },
      { id: 'draft_homework', label: 'Draft homework or a quiz for this class', keywords: ['homework', 'quiz', 'draft', 'worksheet'],
        run: (args) => { const k = concepts.find((x) => (args || '').toLowerCase().includes(x.name.toLowerCase().split(' ')[0])); if (k) setHw((h) => ({ ...h, concept: k.id })); setTimeout(() => makeAssignment(), 50) } },
      { id: 'open_assignment', label: 'Open an assignment to review or grade it', keywords: ['open', 'assignment', 'homework', 'review', 'grade', 'submissions'],
        run: (args) => { const a = c?.assignments.find((x) => (args || '').toLowerCase().includes(x.title.toLowerCase().split(':').pop().trim().split(' ')[0])) || c?.assignments[0]; if (a) setEditing(a.id) } },
    ])
  }, [agent, c, cid, att])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="page classroom">
      <PageHeader title="My classes" purpose={'Students, attendance, homework and material for one class at a time. You can also say it: “sab present, Diya absent”, “give homework on percentages due Friday”.'} />
      {msg && <p className="note info">{msg}</p>}
      <LinkRequests user={user} refreshKey={refreshKey} />

      <div className="row wrap">
        <label className="sr-only" htmlFor="cl-pick">Class</label>
        <select id="cl-pick" aria-label="Class" value={cid || ''} onChange={(e) => setCid(e.target.value)}>
          {classes.length === 0 && <option value="">No classes yet</option>}
          {classes.map((k) => <option key={k.id} value={k.id}>{k.name} ({k.n_students})</option>)}
        </select>
        <span className="muted">or create a class:</span>
        <input aria-label="New class: grade" style={{ width: 70 }} value={form.grade} onChange={(e) => setForm({ ...form, grade: e.target.value })} placeholder="Class" />
        <select aria-label="New class: subject" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })}>
          {['maths', 'science', 'english', 'hindi', 'social science', 'computer'].map((s) => <option key={s}>{s}</option>)}
        </select>
        <input aria-label="New class: section" style={{ width: 90 }} value={form.section} onChange={(e) => setForm({ ...form, section: e.target.value })} placeholder="Section" />
        <button className="ghost" onClick={createClass}>Create class</button>
      </div>

      {c && (
        <>
          <div className="grid four">
            <Metric value={c.students.length} label="students" explain={c.students.length ? 'in this class' : 'add students to begin'} />
            {(() => {
              const pub = c.assignments.filter((a) => a.status === 'published')
              const got = pub.reduce((n, a) => n + a.submitted, 0), want = pub.reduce((n, a) => n + a.enrolled, 0)
              return <Metric value={pub.length ? `${got}/${want}` : '—'} label="homework handed in" explain={pub.length ? 'across published homework' : 'no homework given yet'} />
            })()}
            {(() => {                                         // an average only exists once answers have been handed in and marked
              const marked = c.assignments.filter((a) => a.submitted > 0 && a.mean_score != null)
              const avg = marked.length ? marked.reduce((n, a) => n + a.mean_score, 0) / marked.length : null
              return <Metric value={avg == null ? '—' : pct(avg)} label="average homework score" explain={avg == null ? 'appears after the first answers are handed in' : 'of answers marked so far'} />
            })()}
            <Metric value={interventions.length} label="may need your help" explain="see Insights" onClick={() => setTab('insights')} />
          </div>

          <Tabs label="Class sections" value={tab} onChange={setTab} tabs={[['students', 'Students', c.students.length], ['attendance', 'Attendance'],
            ['homework', 'Homework & quizzes', c.assignments.length], ['content', 'Material', c.content.length], ['insights', 'Insights', interventions.length]]} />
          <div className={`ct-wrap show-${tab}`}>

          <div className="grid two">
            <div className="card ct ct-students">
              <h3>Students <small className="muted">what each one finds hard, from their recorded work</small></h3>
              {c.roster_insight.length === 0 && <p className="muted">No students yet. Paste a list below.</p>}
              <table className="table"><tbody>{c.roster_insight.map((s) => (
                <tr key={s.id}><td><b>{s.name}</b><br /><small className="muted">{s.summary}</small></td>
                  <td><span className={`g-group grp-${s.risk === 'high' ? 'support' : s.risk === 'medium' ? 'on-track' : 'extend'}`}>{s.risk}</span></td>
                  <td><small>{s.attendance == null ? '' : `att. ${pct(s.attendance)}`}</small></td></tr>
              ))}</tbody></table>
              <h4>Add students in bulk</h4>
              <textarea aria-label="Students to add, one per line" rows={4} value={roster} onChange={(e) => setRoster(e.target.value)} placeholder={'One per line: roll, name, parent name\n1, Aarav Sharma, Suresh Sharma\n2, Diya Patel'} />
              <div className="row"><input aria-label="Upload a student list (CSV or text)" type="file" accept=".csv,.txt" onChange={readFile} /><button onClick={importRoster} disabled={!roster.trim() || busy === 'roster'}>Enrol</button></div>
              {c.teachers.length > 0 && <p className="small muted">Teachers: {c.teachers.map((t) => `${t.name} (${t.subject})`).join(', ')}</p>}
            </div>

            <div className="card ct ct-attendance">
              <h3>Attendance today</h3>
              {c.attendance_today.rows.map((r) => (
                <div key={r.id} className="row">
                  <span className="grow small">{r.roll_no ? `${r.roll_no}. ` : ''}{r.name}</span>
                  {['present', 'absent', 'late'].map((st) => (
                    <button key={st} className={`small ${att[r.id] === st ? '' : 'ghost'}`} aria-pressed={att[r.id] === st}
                      aria-label={`${r.name}: ${st}`} onClick={() => setAtt({ ...att, [r.id]: st })}>{att[r.id] === st ? '✓ ' : ''}{st}</button>
                  ))}
                </div>
              ))}
              {c.attendance_today.rows.length > 0 && <button onClick={saveAttendance}>Save attendance</button>}
              <h4>Progress over time</h4>
              <Trend points={c.trend} />
              <h4>Frequently misunderstood</h4>
              {c.analytics.frequently_misunderstood.length === 0 && <p className="muted small">Appears once homework is submitted.</p>}
              {c.analytics.frequently_misunderstood.map((f) => <p key={f.concept_id} className="small"><b>{f.name}</b>: {pct(f.rate)} wrong ({f.answered} answers)</p>)}
              {c.analytics.misconceptions.map((m) => <p key={m.id} className="small muted">Misconception: {m.name} ({m.count}×)</p>)}
            </div>
          </div>

          <div className="card ct ct-insights">
            <h3>Students who may need your help <small className="muted">estimates from learning signals; review before acting</small></h3>
            {interventions.length === 0 && <p className="muted">Nobody stands out right now.</p>}
            {interventions.map((iv) => (
              <div key={iv.key} className="t-iv">
                <div className="row"><b className="grow">{iv.name}</b><span className={`g-group grp-${iv.level === 'high' ? 'support' : 'on-track'}`}>{iv.level}</span></div>
                <small className="muted">{iv.summary}</small>
                <ul className="small">{iv.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
                {iv.recommendation && <p className="small">Suggested: {iv.recommendation}</p>}
                <div className="row">
                  <button className="small" onClick={() => act(iv, 'review')}>I'll handle it</button>
                  <button className="ghost small" onClick={() => act(iv, 'notify')}>Tell the parent</button>
                  <button className="ghost small" onClick={() => act(iv, 'dismiss')}>Not a concern</button>
                </div>
              </div>
            ))}
          </div>

          <div className="grid two">
            <div className="card ct ct-homework">
              <h3>Homework, quizzes and worksheets</h3>
              <div className="row wrap">
                <select aria-label="Type of work" value={hw.kind} onChange={(e) => setHw({ ...hw, kind: e.target.value })}>{['homework', 'quiz', 'worksheet'].map((k) => <option key={k}>{k}</option>)}</select>
                <input aria-label="Homework title" className="grow" value={hw.title} onChange={(e) => setHw({ ...hw, title: e.target.value })} placeholder="Title" />
              </div>
              <div className="row wrap">
                <select aria-label="Questions from" value={hw.content} onChange={(e) => setHw({ ...hw, content: e.target.value })}>
                  <option value="">From a topic…</option>
                  {c.content.filter((x) => x.source_id).map((x) => <option key={x.id} value={x.id}>From material: {x.title}</option>)}
                </select>
                {!hw.content && <select aria-label="Topic" value={hw.concept} onChange={(e) => setHw({ ...hw, concept: e.target.value })}>{concepts.filter((k) => k.id !== 'm-arith').map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select>}
                <input aria-label="Number of questions" type="number" min={1} max={30} style={{ width: 70 }} value={hw.n} onChange={(e) => setHw({ ...hw, n: e.target.value })} />
                <input aria-label="Due date" type="date" value={hw.due} onChange={(e) => setHw({ ...hw, due: e.target.value })} />
                <button onClick={makeAssignment} disabled={busy === 'hw'}>{busy === 'hw' ? 'Generating…' : 'Draft for review'}</button>
              </div>
              <table className="table">
                <thead><tr><th>Title</th><th>Due</th><th>Status</th><th>Submitted</th><th>Avg</th></tr></thead>
                <tbody>{c.assignments.map((a) => (
                  <tr key={a.id} onClick={() => setEditing(a.id)} onKeyDown={(e) => e.key === 'Enter' && setEditing(a.id)} tabIndex={0} role="button"
                    aria-label={`Open ${a.title}`} style={{ cursor: 'pointer' }}>
                    <td>{a.title}<br /><small className="muted">{a.n_items} questions</small></td><td><small>{fmtDate(a.due)}</small></td>
                    <td><small>{a.status}{a.needs_review ? ` · ${a.needs_review} to review` : ''}</small></td>
                    <td>{a.status === 'published' ? `${a.submitted}/${a.enrolled}` : '—'}</td><td>{a.mean_score == null ? '—' : pct(a.mean_score)}</td>
                  </tr>
                ))}</tbody>
              </table>
              <h4>Upcoming exams</h4>
              {c.exams.length === 0 && <p className="muted small">No test scheduled. Add one so students and parents can see it.</p>}
              {c.exams.map((e) => <p key={e.id} className="small"><b>{niceDate(e.day)}</b> {e.title}</p>)}
              <div className="row"><input aria-label="Test name" className="grow" value={exam.title} onChange={(e) => setExam({ ...exam, title: e.target.value })} placeholder="Unit test: fractions" />
                <input aria-label="Test date" type="date" value={exam.day} onChange={(e) => setExam({ ...exam, day: e.target.value })} /><button className="ghost" onClick={addExam}>Add</button></div>
            </div>

            <div className={`card ct ct-content ${focus?.section === 'content' ? 'flash-focus' : ''}`} id="cl-material">
              <h3>Learning material <small className="muted">PDFs and videos are processed so the tutor teaches from them</small></h3>
              <form onSubmit={upload} className="grid">
                <div className="row wrap">
                  <select aria-label="Type of material" value={up.kind} onChange={(e) => setUp({ ...up, kind: e.target.value })}>{KINDS.map((k) => <option key={k}>{k.replace('_', ' ')}</option>)}</select>
                  <input aria-label="Material title" className="grow" value={up.title} onChange={(e) => setUp({ ...up, title: e.target.value })} placeholder="Title, e.g. Ch 4 Quadratic equations" />
                  <input aria-label="Chapter" style={{ width: 120 }} value={up.chapter} onChange={(e) => setUp({ ...up, chapter: e.target.value })} placeholder="Chapter" />
                </div>
                <input aria-label="File to upload" name="file" type="file" />
                {up.kind === 'video' && <input aria-label="YouTube link" value={up.url} onChange={(e) => setUp({ ...up, url: e.target.value })} placeholder="…or a YouTube link" />}
                <div className="row wrap">{concepts.filter((k) => k.id !== 'm-arith').map((k) => (
                  <label key={k.id} className="check-row"><input type="checkbox" checked={up.concepts.includes(k.id)}
                    onChange={(e) => setUp({ ...up, concepts: e.target.checked ? [...up.concepts, k.id] : up.concepts.filter((x) => x !== k.id) })} /><small>{k.name}</small></label>
                ))}</div>
                <button disabled={busy === 'upload'}>{busy === 'upload' ? 'Uploading…' : 'Upload to class'}</button>
              </form>
              {c.content.length === 0 && <p className="muted small">No material yet. Upload a chapter PDF or notes: Guru then teaches and asks questions from it.</p>}
              {c.content.map((x) => <p key={x.id} className="small"><span className="tag">{x.kind}</span> <b>{x.title}</b> <small className="muted">{x.status}{x.units ? ` · ${x.units} passages` : ''}</small></p>)}
            </div>
          </div>
          </div>
        </>
      )}
      {editing && <AssignmentEditor id={editing} onClose={() => setEditing(null)} onChanged={load} />}
    </div>
  )
}
