import React, { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

// The home screen for teachers and parents: a conversation. Dashboards are one sentence away
// ("show me the heat map", "Aarav ki report dikhao") but are never required.

const EXAMPLES = {
  teacher: [
    'Which concepts is my class struggling with?',
    'Kaun se bachche fractions multiply karne mein galti kar rahe hain?',
    'Make five easy percentage questions for the support group',
    'Koi parent ka message aaya hai?',
    'Kaun se bachche saaf nahi bol paate?',
    'Meri awaaz record karo, maths ke liye',
    'Yeh phrase jodo: Shabaash mere sher!',
    'Show me the heat map',
  ],
  parent: [
    'How is my child doing this week?',
    'Beta kis cheez mein galti kar raha hai?',
    'Ghar par main kaise madad kar sakti hoon?',
    'Teacher ko bata dijiye ki kal tabiyat kharab thi, homework nahi hua',
    'Teacher ka jawab aaya kya?',
    'Woh bolne mein kaisa hai, pronunciation theek hai?',
    'Is hafte ki report sunao',
    'Maths mein mushkil kyun ho rahi hai?',
    'Jab woh absent tha tab kya hua?',
    'Teacher se milna hai',
    'Pichhle do test ki tulna karo',
  ],
}

function Card({ data }) {
  if (!data) return null
  if (data.practice) {
    return (
      <div className="vh-card">
        <small className="muted">{data.practice.group} · {data.practice.concept} · answers computed by code</small>
        <ol>{data.practice.items.map((it, i) => <li key={i}>{it.question} <small className="muted">→ {it.answer}</small></li>)}</ol>
      </div>
    )
  }
  if (data.oral) {
    return (
      <div className="vh-card">
        <small className="muted">Oral test</small>
        <ol>{data.oral.map((o, i) => <li key={i}>{o.question} <small className="muted">answer {o.answer}; “{o.if_student_says}” suggests {o.that_means.toLowerCase()}</small></li>)}</ol>
      </div>
    )
  }
  if (data.messages?.length) {
    return <div className="vh-card">{data.messages.map((m) => <p key={m.id} className="small">“{m.text}” <small className="muted">· {m.parent || m.teacher} · {m.when}</small></p>)}</div>
  }
  if (data.pending?.kind === 'send') return <div className="vh-card pending-msg"><small className="muted">Waiting for your yes · say “haan, bhej do” or “nahi”</small><p className="small">“{data.pending.text}”</p></div>
  if (data.capture) return <div className="vh-card"><small className="muted">Read this line aloud</small><p><b>“{data.capture.lines[data.capture.line]}”</b></p></div>
  if (data.demo_job) return <div className="vh-card"><small className="muted">Simulating the demo class in the background…</small></div>
  return null
}

const KIND_LABEL = { complaint: 'Complaint', feedback: 'Feedback', concern: 'Concern', question: 'Question', praise: 'Thanks', information: 'Note' }

function TeacherMessages({ agent, refreshKey }) {
  const [msgs, setMsgs] = useState([])
  useEffect(() => { api.get('/api/agent/messages/teacher').then(setMsgs).catch(() => {}) }, [refreshKey, agent.turns.length])
  if (!msgs.length) return null
  const unread = msgs.filter((m) => !m.read_at).length
  return (
    <div className="card">
      <h3>From parents {unread > 0 && <span className="tag warn">{unread} new</span>}</h3>
      {msgs.slice(0, 5).map((m) => (
        <div key={m.id} className={`msg ${m.read_at ? '' : 'unread'} ${m.urgency}`}>
          <div className="row"><small className="grow"><b>{m.parent}</b> · {m.student}'s parent · {m.when}</small>
            <span className="tag">{m.urgency === 'urgent' ? 'Urgent · ' : ''}{KIND_LABEL[m.kind]}</span></div>
          <p className="small">“{m.text}”</p>
          {m.summary && <small className="muted">Summary: {m.summary}</small>}
          <div className="row">
            <small className="muted grow">{m.status === 'answered' ? 'Answered' : m.status === 'resolved' ? 'Resolved' : `Reply by saying: “${m.student} ke parent ko bolo…”`}</small>
            {m.status === 'open' && <button className="ghost small" onClick={() => api.post(`/api/agent/messages/${m.id}/resolve`).then(() => setMsgs((x) => x.map((y) => y.id === m.id ? { ...y, status: 'resolved' } : y)))}>Mark resolved</button>}
          </div>
        </div>
      ))}
      {unread > 0 && <button className="ghost small" onClick={() => agent.send('Parents ke message sunao')}>Read them to me</button>}
    </div>
  )
}

function ParentMessages({ user, childId, agent }) {
  const [msgs, setMsgs] = useState([])
  useEffect(() => { api.get(`/api/agent/messages/parent/${user.id}${childId ? `?student_id=${childId}` : ''}`).then(setMsgs).catch(() => {}) }, [user.id, childId, agent.turns.length])
  return (
    <div className="card">
      <h3>Talk to the teacher</h3>
      <p className="small muted">Just say what you want the teacher to know: a complaint, feedback, a worry or a question. I read it back and send it only after you say yes.</p>
      {msgs.slice(0, 6).map((m) => (
        <div key={m.id} className={`msg ${m.direction}`}>
          <small className="muted">{m.direction === 'to_teacher' ? 'You' : `Teacher${m.teacher ? ` ${m.teacher}` : ''}`} · {m.when}
            {m.direction === 'to_teacher' && ` · ${m.status === 'answered' ? 'answered' : m.read_at ? 'seen' : 'delivered'}`}</small>
          <p className="small">{m.text}</p>
        </div>
      ))}
    </div>
  )
}

function TeacherSide({ refreshKey }) {
  const [ov, setOv] = useState(null)
  useEffect(() => { api.get('/api/guru/teacher/overview').then(setOv).catch(() => {}) }, [refreshKey])
  if (!ov) return null
  if (!ov.students) return <div className="card"><h3>Your class</h3><p className="muted">No lessons yet. Say “load the demo class” to explore with simulated students.</p></div>
  return (
    <div className="card">
      <h3>Your class at a glance</h3>
      <div className="grid two">
        <div className="stat"><b>{ov.students}</b><small>students with lessons so far</small></div>
        <div className="stat"><b>{ov.groups.support.length}</b><small>need support</small></div>
        <div className="stat"><b>{ov.misconceptions.reduce((a, m) => a + m.confirmed, 0)}</b><small>mistake patterns confirmed</small></div>
        <div className="stat"><b>{ov.alerts.length}</b><small>alerts to review</small></div>
      </div>
      {ov.concepts[0]?.struggling > 0 && <p className="small">Most difficulty: <b>{ov.concepts[0].name}</b> ({ov.concepts[0].struggling} students)</p>}
      {ov.demo && <p className="note warn small">Includes simulated demo students.</p>}
    </div>
  )
}

function ParentSide({ user, childId, setChildId }) {
  const [kids, setKids] = useState([])
  useEffect(() => { api.get(`/api/agent/parent/${user.id}/children`).then(setKids).catch(() => {}) }, [user.id])
  if (!kids.length) return <div className="card"><h3>Your children</h3><p className="muted">No child linked yet. Use “Edit profile” in the sidebar to link your child.</p></div>
  return (
    <div className="card">
      <h3>Your children</h3>
      {kids.map((k) => (
        <div key={k.id} className={`vh-kid ${k.id === childId ? 'on' : ''}`} onClick={() => setChildId(k.id)}>
          <b>{k.name}</b>
          <p className="small">{k.summary}</p>
        </div>
      ))}
    </div>
  )
}

export default function VoiceHome({ role, user, agent, childId, setChildId, refreshKey }) {
  const endRef = useRef()
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [agent.turns, agent.state])
  return (
    <div className="page voice-home">
      <div className="vh-main">
        <h1>{role === 'teacher' ? 'Your teaching assistant' : `Hello, ${user.name}`}</h1>
        <p className="lead">Just talk, in English, Hindi or both, and say it however you like. There are no special commands.
          {role === 'teacher' ? ' Every number you hear comes from your students’ recorded answers.' : ' Everything you hear comes from your child’s own lessons.'}</p>
        <div className="vh-thread">
          {agent.turns.map((t, i) => (
            <div key={i} className={`bubble ${t.who === 'user' ? 'user' : 'assistant'}`}>
              <p>{t.text}</p>
              {t.res && <Card data={t.res.data} />}
              {t.res && t.who === 'agent' && (
                <div className="bubble-foot">
                  <button className="ghost small" onClick={() => agent.replay(t.res)}>Listen</button>
                  {t.res.understood && <small title={t.res.understood.error || ''}>understood as {t.res.understood.action.replace(/_/g, ' ')} · {t.res.understood.source}</small>}
                </div>
              )}
            </div>
          ))}
          {agent.state === 'thinking' && <div className="bubble assistant pending">Thinking…</div>}
          <div ref={endRef} />
        </div>
      </div>
      <aside className="vh-side">
        {role === 'teacher' ? <TeacherMessages agent={agent} refreshKey={refreshKey} /> : null}
        {role === 'teacher' ? <TeacherSide refreshKey={refreshKey} /> : <ParentSide user={user} childId={childId} setChildId={setChildId} />}
        {role === 'parent' && <ParentMessages user={user} childId={childId} agent={agent} />}
        <div className="card">
          <h3>For example <small className="muted">or say it your own way</small></h3>
          {EXAMPLES[role].map((x) => <button key={x} className="ghost small example" onClick={() => agent.send(x)}>{x}</button>)}
        </div>
      </aside>
    </div>
  )
}
