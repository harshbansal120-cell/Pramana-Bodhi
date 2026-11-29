import React, { useEffect, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'

// A parent's report on one child: plain language, built from the child's own lessons.
// Secondary to the voice home; voice can open it ("report dikhao").

export default function Parent({ user, childId, setChildId }) {
  const [kids, setKids] = useState([])
  const [d, setD] = useState(null)
  const [error, setError] = useState('')
  const [school, setSchool] = useState(null)
  const [weekly, setWeekly] = useState(null)
  useEffect(() => {
    if (childId) api.get(`/api/core/parent/${user.id}/weekly/${childId}`).then(setWeekly).catch(() => setWeekly(null))
  }, [user.id, childId])
  useEffect(() => {
    if (childId) api.get(`/api/school/students/${childId}/parent-view?parent_id=${user.id}`).then(setSchool).catch(() => setSchool(null))
  }, [user.id, childId])
  useEffect(() => {
    api.get(`/api/agent/parent/${user.id}/children`).then((k) => {
      setKids(k)
      if (!childId && k[0]) setChildId(k[0].id)
    }).catch((e) => setError(e.message))
  }, [user.id])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!childId) return
    setD(null)
    api.get(`/api/agent/parent/${user.id}/children/${childId}`).then(setD).catch((e) => setError(e.message))
  }, [user.id, childId])

  if (!kids.length) return <div className="page"><h1>Child report</h1><p className="muted">No child linked yet. Use “Edit profile” to link your child.</p>{error && <p className="note bad">{error}</p>}</div>
  const s = d?.snapshot
  return (
    <div className="page parent">
      <div className="row">
        <h1 className="grow">{s ? `${s.child}'s report` : 'Child report'}</h1>
        {kids.length > 1 && (
          <select value={childId || ''} onChange={(e) => setChildId(e.target.value)}>
            {kids.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
          </select>
        )}
      </div>
      {error && <p className="note bad">{error}</p>}
      {s && (
        <>
          <p className="lead">{kids.find((k) => k.id === childId)?.summary}</p>
          <div className="grid four">
            <div className="stat"><b>{s.days_practised_this_week}</b><small>days practised this week</small></div>
            <div className="stat"><b>{s.answers_this_week}</b><small>answers this week</small></div>
            <div className="stat"><b>{s.topics.filter((t) => t.status === 'strong').length}</b><small>strong topics</small></div>
            <div className="stat"><b>{s.last_practised || '—'}</b><small>last practised</small></div>
          </div>
          {weekly && (
            <div className="card">
              <h3>This week <small className="muted">ask any time: “mera bachcha is hafte kya seekha?”</small></h3>
              <p>{weekly.say}</p>
              <div className="grid three">
                <div><h4>Learned</h4><p className="small">{weekly.learned.join(', ') || '—'}</p></div>
                <div><h4>Doing well</h4><p className="small">{weekly.doing_well.join(', ') || '—'}</p></div>
                <div><h4>Needs support</h4><p className="small">{weekly.needs_support.join(', ') || '—'}</p></div>
              </div>
              <h4>At home, no phone needed</h4>
              {weekly.home_activities.map((a, i) => <p key={i} className="small">🏠 <b>{a.concept}:</b> {a.activity}</p>)}
            </div>
          )}
          {school && (
            <div className="card">
              <h3>School <small className="muted">{school.classes.join(', ') || 'not in a class yet'}</small></h3>
              <div className="grid four">
                <div className="stat"><b>{school.homework.overdue.length + school.homework.pending.length}</b><small>homework to do{school.homework.overdue.length ? ` (${school.homework.overdue.length} overdue)` : ''}</small></div>
                <div className="stat"><b>{school.attendance_last_30_days.rate_pct == null ? '—' : `${school.attendance_last_30_days.rate_pct}%`}</b><small>attendance, last 30 days</small></div>
                <div className="stat"><b>{school.study_minutes_this_week}</b><small>minutes studied this week</small></div>
                <div className="stat"><b>{school.upcoming_exams[0]?.day || '—'}</b><small>{school.upcoming_exams[0]?.title || 'no exam scheduled'}</small></div>
              </div>
              {school.homework.overdue.map((t) => <p key={t} className="small bad-text">Overdue: {t}</p>)}
              {school.homework.pending.map((t) => <p key={t} className="small">To do: {t}</p>)}
              {school.homework.completed.map((h) => <p key={h.title} className="small muted">Done: {h.title}{h.score_pct != null ? ` · ${h.score_pct}%` : ''}</p>)}
              {school.teacher_feedback.length > 0 && <><h4>From the teacher</h4>{school.teacher_feedback.map((f, i) => <p key={i} className="small">“{f.text}” <span className="muted">{f.from} · {f.when}</span></p>)}</>}
              {school.needs_extra_support && <p className="note warn small">Some extra support would help: {school.support_reasons.join('; ')}</p>}
            </div>
          )}
          <div className="grid two">
            <div className="card">
              <h3>Topics</h3>
              {s.topics.length === 0 && <p className="muted">No lessons yet.</p>}
              {s.topics.map((t) => (
                <div key={t.topic} className="g-mastery">
                  <div className="row"><small className="grow">{t.topic}</small><small>{t.status} · {t.mastery_pct}%</small></div>
                  <div className="bar"><div style={{ width: `${t.mastery_pct}%`, background: masteryColor(t.mastery_pct / 100) }} /></div>
                </div>
              ))}
              {s.learning_now && <p className="small muted">Learning now: {s.learning_now}</p>}
            </div>
            <div className="card">
              <h3>Mistakes to watch, and how to help at home</h3>
              {s.mistake_patterns.length === 0 && <p className="muted">No repeated mistake found. Guru only reports one after checking it with a follow-up question.</p>}
              {s.mistake_patterns.map((m, i) => (
                <div key={i} className="p-pattern">
                  <div className="row"><b className="grow">{m.what_child_believes}</b><span className={`g-status s-${m.status === 'fixed' ? 'resolved' : m.status === 'seen repeatedly' ? 'confirmed' : 'suspected'}`}>{m.status}</span></div>
                  <small className="muted">{m.topic}</small>
                  <p className="small">At home: {m.home_activity}</p>
                </div>
              ))}
              {s.teacher_alerts.length > 0 && <><h4>Flagged for the teacher</h4>{s.teacher_alerts.map((a, i) => <p key={i} className="small">{a}</p>)}</>}
            </div>
          </div>
          <div className="card">
            <h3>How {s.child} speaks <small className="muted">out of 100, from speaking practice and lessons</small></h3>
            {!s.speaking?.skills?.length && <p className="muted small">No speaking practice yet. {s.child} can tell Guru: “meri pronunciation check karo”.</p>}
            {s.speaking?.skills?.map((k) => (
              <div key={k.skill} className="g-mastery">
                <div className="row"><small className="grow">{k.skill}</small><small>{k.score_out_of_100}{k.trend ? ` · ${k.trend}` : ''}</small></div>
                <div className="bar"><div style={{ width: `${k.score_out_of_100}%`, background: masteryColor(k.score_out_of_100 / 100) }} /></div>
              </div>
            ))}
          </div>
          <div className="card">
            <h3>Recent conversation with Guru</h3>
            <div className="transcript">
              {d.turns.length === 0 && <p className="muted">Nothing yet.</p>}
              {d.turns.map((t, i) => <p key={i} className={t.role}><b>{t.role === 'guru' ? 'Guru' : s.child}:</b> {t.text}</p>)}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
