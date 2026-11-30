import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import { EmptyState, Icon, ProgressChip } from '../components/ui.jsx'

// The teacher's first screen: today in each class, who needs attention (and what to do), and the common actions.
// Data: /api/school/classes, /api/school/classes/{id} (attendance today, homework, analytics), /api/school/interventions.

export default function TeacherHome({ user, agent, setPage, setFocus, refreshKey }) {
  const [classes, setClasses] = useState(null)
  const [details, setDetails] = useState({})
  const [attention, setAttention] = useState([])
  const [err, setErr] = useState('')
  const [tries, setTries] = useState(0)

  useEffect(() => {
    setErr('')
    api.get(`/api/school/classes?teacher_id=${user.id}`).then((cs) => {
      setClasses(cs)
      cs.slice(0, 8).forEach((c) => api.get(`/api/school/classes/${c.id}`).then((d) => setDetails((x) => ({ ...x, [c.id]: d }))).catch(() => {}))
    }).catch((e) => setErr(e.message))
    api.get('/api/school/interventions').then(setAttention).catch(() => setAttention([]))
  }, [user.id, refreshKey, tries])

  // open My classes on a given section of a given class (Classroom reads focus.section / focus.class_id)
  const open = (section, classId) => { setPage('classroom'); setFocus({ section, class_id: classId || null, n: Date.now() }) }
  const first = (user.name || '').split(' ')[0]

  return (
    <div className="page teacher-home">
      <div className="page-head">
        <div className="grow"><h1>Namaste, {first}</h1><p>Today in your classes, and who could use your help.</p></div>
      </div>

      <div className="quick-actions" role="group" aria-label="Quick actions">
        <button onClick={() => open('attendance')}><Icon name="check" /> Take attendance</button>
        <button onClick={() => open('students')}><Icon name="users" /> Add students</button>
        <button onClick={() => open('content')}><Icon name="book" /> Add material</button>
        <button onClick={() => open('homework')}><Icon name="plan" /> Give homework</button>
        <button className="ghost" onClick={() => setPage('home')}><Icon name="chat" /> Ask the assistant</button>
      </div>

      {err && !classes && <p className="note bad" role="alert">Could not load your classes: {err} <button className="ghost small" onClick={() => setTries((x) => x + 1)}>Try again</button></p>}
      {classes && classes.length === 0 && (
        <EmptyState icon="users" title="Create your first class" action="Create a class" onAction={() => open('students')}>
          Add a class, then your students. Attendance, homework and learning insights appear here as soon as students start.
        </EmptyState>
      )}

      <div className="class-cards">
        {(classes || []).map((c) => {
          const d = details[c.id]
          const rows = d?.attendance_today?.rows || []
          const marked = rows.filter((r) => r.status).length
          const absent = rows.filter((r) => r.status === 'absent').length
          const hw = (d?.assignments || []).filter((a) => a.status === 'published')
          const toReview = hw.reduce((n, a) => n + (a.needs_review || 0), 0)
          return (
            <section key={c.id} className="card class-card">
              <div className="row"><h3 className="grow">{c.name}</h3><span className="muted small">{c.n_students} students</span></div>
              <ul className="class-facts">
                <li>{!d ? '…' : marked === 0 ? <ProgressChip kind="try">Attendance not taken today</ProgressChip>
                  : <ProgressChip kind="good">Attendance done{absent ? ` · ${absent} absent` : ''}</ProgressChip>}</li>
                <li>{!d ? '' : hw.length === 0 ? <span className="muted small">No homework given yet</span>
                  : <span className="small">{hw.length} homework · {hw[0].submitted}/{hw[0].enrolled} handed in “{hw[0].title}”</span>}</li>
                {toReview > 0 && <li><ProgressChip kind="info">{toReview} answers to check</ProgressChip></li>}
              </ul>
              <div className="row wrap">
                <button className="small" onClick={() => open('students', c.id)}>Open class</button>
                {marked === 0 && d && <button className="ghost small" onClick={() => open('attendance', c.id)}>Take attendance</button>}
                <button className="ghost small" onClick={() => open('homework', c.id)}>Homework</button>
              </div>
            </section>
          )
        })}
      </div>

      <section className="card">
        <div className="row"><h3 className="grow"><Icon name="insight" /> Needs your attention</h3>
          <button className="ghost small" onClick={() => setPage('teacher')}>All insights →</button></div>
        {attention.length === 0 && <p className="muted">No student stands out right now. Flags appear here when someone keeps making the same mistake, misses class or falls behind.</p>}
        <ul className="attention">
          {attention.slice(0, 5).map((a) => (
            <li key={a.key}>
              <div className="row"><b className="grow">{a.name}</b><ProgressChip kind={a.level === 'high' ? 'try' : 'info'}>{a.level === 'high' ? 'Needs help soon' : 'Keep an eye on'}</ProgressChip></div>
              <p className="small"><b>What to do:</b> {a.recommendation}</p>
              <p className="small muted">Why: {(a.reasons || []).join('; ')}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
