import React, { useEffect, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'

// A parent's report on one child: plain language, built from the child's own lessons.
// Secondary to the voice home; voice can open it ("report dikhao").

export default function Parent({ user, childId, setChildId }) {
  const [kids, setKids] = useState([])
  const [d, setD] = useState(null)
  const [error, setError] = useState('')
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
