import React, { useCallback, useEffect, useState } from 'react'
import { api, masteryColor, pct, useAction } from '../api.js'
import { Metric, niceDate } from '../components/ui.jsx'

// The Parent Learning & Engagement Portal: Understand (overview, journey, attendance & homework, achievements),
// Participate (teacher communication), Support (home learning, weekly briefing). Voice-first: every section has a
// 🔊 Listen button and can be opened or asked about by voice ("is hafte ki report sunao", "ghar par kya karaun").
// Everything comes from the child's own records; nothing is shown until a child is linked and authorised.

const speakLang = (user) => (user.language === 'en' ? 'en' : 'hinglish')

function useChild(user, childId, view, refreshKey) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!childId) { setD(null); return }
    setD(null); setErr('')
    api.get(`/api/family/${user.id}/child/${childId}/${view}`).then(setD).catch((e) => setErr(e.message))
  }, [user.id, childId, view, refreshKey])
  return [d, err]
}

function Listen({ agent, user, text }) {
  if (!text) return null
  return <button className="ghost small listen" onClick={() => agent?.speak?.({ say: text, lang: speakLang(user) })} aria-label="Listen">🔊 Listen</button>
}

function Head({ title, hint, agent, user, say, children }) {
  return (
    <div className="row pp-head">
      <div className="grow"><h1>{title}</h1>{hint && <p className="muted small">{hint}</p>}</div>
      {children}
      <Listen agent={agent} user={user} text={say} />
    </div>
  )
}

function ChildPicker({ kids, childId, setChildId }) {
  if (kids.length < 2) return null
  return (
    <select value={childId || ''} onChange={(e) => setChildId(e.target.value)} aria-label="Child">
      {kids.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
    </select>
  )
}

// ---- first step: link a child (authorised by the school code, or approved by the teacher)

export function LinkChild({ user, onLinked, agent }) {
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [res, setRes] = useState(null)
  const [status, setStatus] = useState(null)
  const act = useAction()
  useEffect(() => { api.get(`/api/family/${user.id}/status`).then(setStatus).catch(() => {}) }, [user.id, res])
  const submit = () => act.run('link', async () => {
    const r = await api.post(`/api/family/${user.id}/link`, { child_name: name, code })
    setRes(r)
    if (r.status === 'linked') onLinked?.(r.student)
  })
  const intro = "Let's start by linking your child. Type or say your child's name and the 4-digit school code from the class teacher. Without a code, the teacher approves the link first."
  return (
    <div className="page parent-portal">
      <Head title="Link your child" hint="Step 1 of 1 · nothing is shown until your child is linked" agent={agent} user={user} say={intro} />
      <div className="card pp-link">
        <p>{intro}</p>
        <p className="muted small">By voice: “Mera beta Aarav hai, code 4821” or “My daughter is Riya”.</p>
        <div className="row wrap">
          <label>Child's name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Aarav" /></label>
          <label>School code (optional)<input value={code} inputMode="numeric" maxLength={4} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} placeholder="4 digits" /></label>
          <button disabled={(!name.trim() && code.length !== 4) || act.busy === 'link'} onClick={submit}>{act.busy === 'link' ? 'Linking…' : 'Link my child'}</button>
        </div>
        {act.error && <p className="note bad small" role="alert">{act.error}</p>}
        {res && <p className={`note ${res.ok ? 'info' : 'bad'} small`}>{res.status === 'linked' ? `${res.student.name} is linked. Opening the overview…` : res.message}</p>}
        {status?.requests?.filter((r) => r.status === 'pending').map((r) => <p key={r.id} className="small muted">⏳ Waiting for the teacher to approve: {r.child_name}</p>)}
      </div>
    </div>
  )
}

// ---- 1. overview + the weekly briefing

export function Overview({ user, childId, kids, setChildId, agent, setPage, refreshKey }) {
  const [d, err] = useChild(user, childId, 'overview', refreshKey)
  const [b] = useChild(user, childId, 'briefing', refreshKey)
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!d) return <p className="muted page">Loading…</p>
  const att = d.attendance
  return (
    <div className="page parent-portal">
      <Head title={`How is ${d.child} doing?`} hint="Right now, from school records and practice with Guru" agent={agent} user={user} say={d.say}>
        <ChildPicker kids={kids} childId={childId} setChildId={setChildId} />
      </Head>
      <p className="lead">{d.say}</p>
      <div className="grid four">
        <Metric onClick={() => setPage('pjourney')} value={d.progress.topics_practised ? `${d.progress.understood} of ${d.progress.topics_practised}` : '—'}
          label="topics understood" explain={d.progress.topics_practised ? 'of the topics practised with Guru' : 'no practice yet'} />
        <Metric onClick={() => setPage('attendance')} value={att.rate_pct == null ? '—' : `${att.rate_pct}%`} label="attendance"
          explain={att.rate_pct == null ? 'the school has not recorded it yet' : 'of school days in the last 30 days'} />
        <Metric onClick={() => setPage('attendance')} value={d.homework.pending.length + d.homework.overdue.length} label="homework to do"
          explain={d.homework.overdue.length ? `${d.homework.overdue.length} past the due date` : 'nothing late'} />
        <Metric value={d.upcoming_tests[0] ? niceDate(d.upcoming_tests[0].day) : '—'} label={d.upcoming_tests[0]?.title || 'next test'}
          explain={d.upcoming_tests[0] ? 'next test' : 'no test scheduled'} />
      </div>
      {b && (
        <div className="card pp-briefing">
          <div className="row"><h3 className="grow">📻 This week's briefing</h3><Listen agent={agent} user={user} text={b.say_translated || b.say} /></div>
          <p>{b.say_translated || b.say}</p>
          <div className="grid three small">
            <div><h4>Learned</h4>{b.learned.join(', ') || '—'}</div>
            <div><h4>Improved</h4>{b.improved.join(', ') || '—'}</div>
            <div><h4>Still difficult</h4>{b.difficult.join(', ') || '—'}</div>
          </div>
          <p className="small">🏠 <b>At home:</b> {b.home_activity.activities[0]}</p>
          {b.teacher_intervention.recommended
            ? <p className="note warn small">Talking to the teacher would help. {b.teacher_intervention.reasons.join('. ')}. <button className="ghost small" onClick={() => setPage('messages')}>Message the teacher</button></p>
            : <p className="small muted">No extra teacher support seems needed right now.</p>}
          <small className="muted">{b.evidence_note}</small>
        </div>
      )}
      <div className="grid two">
        <div className="card">
          <h3>Needs support</h3>
          {d.needs_support.length === 0 && <p className="muted small">Nothing confirmed. Guru only reports a difficulty after checking it with follow-up questions.</p>}
          {d.needs_support.map((x) => <p key={x.name} className="small"><b>{x.name}</b> <span className="muted">· seen in {x.evidence.difficulty} answer{x.evidence.difficulty === 1 ? '' : 's'}</span></p>)}
          <button className="ghost small" onClick={() => setPage('homelearn')}>How to help at home →</button>
        </div>
        <div className="card">
          <h3>From the teacher</h3>
          {d.teacher_updates.length === 0 && <p className="muted small">No new updates.</p>}
          {d.teacher_updates.map((u, i) => <p key={i} className="small">“{u.text}” <span className="muted">{u.from} · {u.when}</span></p>)}
          <h4>Recent achievements</h4>
          {d.achievements.length === 0 && <p className="muted small">They'll appear here as your child makes progress.</p>}
          {d.achievements.map((a, i) => <p key={i} className="small">🎉 {a.text}</p>)}
        </div>
      </div>
    </div>
  )
}

// ---- 2. learning journey

export function ParentJourney({ user, childId, agent, setPage, refreshKey }) {
  const [d, err] = useChild(user, childId, 'journey', refreshKey)
  const [why, setWhy] = useState('')
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!d) return <p className="muted page">Loading…</p>
  const askWhy = async () => { const r = await api.get(`/api/family/${user.id}/child/${childId}/why`); setWhy(r.say); agent?.speak?.({ say: r.say, lang: speakLang(user) }) }
  return (
    <div className="page parent-portal">
      <Head title={`${d.child}'s learning journey`} hint="What is my child learning, and where are they struggling?" agent={agent} user={user} say={d.say} />
      <p className="lead">{d.say}</p>
      <p className="note info small">{d.evidence_note}</p>
      <div className="grid three">
        <div className="card"><h4>Understands well</h4><p className="small">{d.understood.join(', ') || '—'}</p></div>
        <div className="card"><h4>Needs attention</h4><p className="small">{d.areas_needing_attention.join(', ') || '—'}</p>
          {d.struggling.length > 0 && <button className="ghost small" onClick={askWhy}>Why is this hard?</button>}</div>
        <div className="card"><h4>Time to revise</h4><p className="small">{d.needs_revision.join(', ') || '—'}</p></div>
      </div>
      {why && <p className="note small">{why}</p>}
      {Object.entries(d.chapters).map(([topic, cs]) => (
        <div key={topic} className="card">
          <h3>{topic}</h3>
          {cs.map((c) => (
            <div key={c.concept_id} className="g-mastery">
              <div className="row"><small className="grow"><b>{c.name}</b> · {c.words}{c.revise ? ' · revise soon' : ''}</small><small className="muted">{c.answers} answers</small></div>
              <div className="bar"><div style={{ width: `${Math.round((c.mastery || 0) * 100)}%`, background: masteryColor(c.mastery || 0) }} /></div>
              <small className="muted">{c.simple}</small>
            </div>
          ))}
        </div>
      ))}
      <div className="grid two">
        <div className="card">
          <h3>Common mistakes</h3>
          {d.mistakes.length === 0 && <p className="muted small">No repeated mistake found.</p>}
          {d.mistakes.map((m, i) => <p key={i} className="small"><b>{m.topic}:</b> {m.belief} <span className={`g-status s-${m.status === 'observed' ? 'confirmed' : m.status === 'fixed' ? 'resolved' : 'suspected'}`}>{m.label}</span></p>)}
        </div>
        <div className="card">
          <h3>Compared with {d.child}'s own past</h3>
          {d.compared_with_self ? <p className="small">This week {pct(d.compared_with_self.this_week)} correct, last week {pct(d.compared_with_self.last_week)}.</p> : <p className="muted small">Not enough weeks of practice yet.</p>}
          <div className="pp-weeks">{d.weekly.map((w) => <div key={w.week_start} title={`${w.week_start}: ${w.answers} answers`} style={{ height: `${Math.round((w.accuracy || 0) * 60) + 4}px` }} />)}</div>
          <small className="muted">Never compared with other children.</small>
        </div>
      </div>
      <button className="ghost" onClick={() => setPage('report')}>Open the full report (topics, speaking, recent conversation) →</button>
    </div>
  )
}

// ---- 3 + 4. attendance and homework

export function AttendanceHomework({ user, childId, agent, refreshKey }) {
  const [a, err] = useChild(user, childId, 'attendance', refreshKey)
  const [h] = useChild(user, childId, 'homework', refreshKey)
  const [cmp, setCmp] = useState(null)
  const [abs, setAbs] = useState('')
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!a || !h) return <p className="muted page">Loading…</p>
  const color = { present: 'good', late: 'warn-text', absent: 'bad-text' }
  return (
    <div className="page parent-portal">
      <Head title="Attendance & homework" hint="Is my child attending regularly? What homework is due?" agent={agent} user={user} say={`${a.say} ${h.say}`} />
      <div className="grid two">
        <div className="card">
          <div className="row"><h3 className="grow">Attendance</h3><Listen agent={agent} user={user} text={a.say} /></div>
          <p>{a.say}</p>
          <div className="pp-weeks att">{a.weekly.map((w) => <div key={w.week_ending} title={`week to ${w.week_ending}: ${w.present}/${w.marked}`} style={{ height: `${w.rate == null ? 2 : Math.round(w.rate * 60) + 4}px` }} />)}</div>
          {a.trend && <small className="muted">Trend: {a.trend}</small>}
          <div className="pp-days">{a.records.slice(0, 20).map((r) => <span key={r.day} className={`chip ${color[r.status] || ''}`} title={r.status}>{niceDate(r.day)} · {r.status === 'present' ? '✓ present' : r.status === 'late' ? 'late' : 'absent'}</span>)}</div>
          {a.notes.length > 0 && <><h4>Absence notes</h4>{a.notes.map((n, i) => <p key={i} className="small">“{n.text}” <span className="muted">{n.from} · {n.when}</span></p>)}</>}
          {a.absences.length > 0 && <button className="ghost small" onClick={async () => setAbs((await api.get(`/api/family/${user.id}/child/${childId}/absence`)).say)}>What was missed?</button>}
          {abs && <p className="note small">{abs}</p>}
        </div>
        <div className="card">
          <div className="row"><h3 className="grow">Homework</h3><Listen agent={agent} user={user} text={h.say} /></div>
          <p>{h.say}</p>
          {h.overdue.map((x) => <p key={x.id} className="small try-text">Past the due date: {x.title}{x.due_day ? ` (was due ${niceDate(x.due_day)})` : ''}</p>)}
          {h.pending.map((x) => <p key={x.id} className="small">To do: {x.title}{x.due_day ? ` · due ${niceDate(x.due_day)}` : ''}</p>)}
          {h.completed.map((x) => <p key={x.id} className="small muted">Done: {x.title}{x.score_pct != null ? ` · ${x.score_pct}%` : ''}{x.on_time ? ' · on time' : ''}{x.feedback ? ` · “${x.feedback}”` : ''}</p>)}
          <small className="muted">Handed in {h.consistency.done} of {h.consistency.total} · {h.consistency.on_time} on time</small>
          {h.suggested_revision.length > 0 && <p className="small">Suggested revision: {h.suggested_revision.join(', ')}</p>}
          <button className="ghost small" onClick={async () => setCmp(await api.get(`/api/family/${user.id}/child/${childId}/compare-tests`))}>Compare the last two tests</button>
          {cmp && <p className="note small">{cmp.say}</p>}
        </div>
      </div>
    </div>
  )
}

// ---- 6. home learning

export function HomeLearning({ user, childId, agent, refreshKey }) {
  const [d, err] = useChild(user, childId, 'home-learning', refreshKey)
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!d) return <p className="muted page">Loading…</p>
  return (
    <div className="page parent-portal">
      <Head title="Help at home" hint={d.note} agent={agent} user={user} say={d.say} />
      <div className="card pp-goals"><h3>This week's goals</h3>{d.weekly_goals.map((g) => <p key={g} className="small">☐ {g}</p>)}</div>
      {d.cards.map((c) => (
        <div key={c.concept_id} className="card pp-home">
          <div className="row"><h3 className="grow">{c.concept} <small className="muted">{c.mastery_words}</small></h3>
            <Listen agent={agent} user={user} text={`${c.simple} ${c.activities.join(' ')}`} /></div>
          <p className="small"><b>What it means:</b> {c.simple}</p>
          {c.activities.map((x, i) => <p key={i}>🏠 {x}</p>)}
        </div>
      ))}
      {d.misconception_tips.length > 0 && (
        <div className="card">
          <h3>When the same mistake comes up</h3>
          {d.misconception_tips.map((t, i) => <p key={i} className="small"><b>{t.topic}</b> ({t.certainty === 'observed' ? 'seen repeatedly' : 'possible, not confirmed'}): {t.belief}. {t.tip}</p>)}
        </div>
      )}
    </div>
  )
}

// ---- 5. teacher communication

export function Communication({ user, childId, agent, refreshKey }) {
  const [k, setK] = useState(0)
  const [d, err] = useChild(user, childId, 'communication', `${refreshKey}:${k}`)
  const [text, setText] = useState('')
  const [kind, setKind] = useState('')
  const act = useAction()       // a message is outward-facing: never sent twice, failures shown
  const send = () => act.run('send', async () => { await api.post(`/api/family/${user.id}/child/${childId}/message`, { text, kind: kind || null }); setText(''); setKind(''); setK((x) => x + 1) })
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!d) return <p className="muted page">Loading…</p>
  return (
    <div className="page parent-portal">
      <Head title="Talk to the teacher" hint={d.how} agent={agent} user={user} say={d.how} />
      <div className="grid two">
        <div className="card">
          <h3>New message</h3>
          <div className="row wrap">{[['', 'Message'], ['question', 'Ask about performance'], ['concern', 'Raise a concern'], ['absence', 'Absence note'], ['meeting', 'Request a meeting']].map(([v, l]) => (
            <button key={l} className={`chip ${kind === v ? 'on' : ''}`} onClick={() => setKind(v)}>{l}</button>))}</div>
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={kind === 'meeting' ? 'When can you come, and what would you like to discuss?' : 'Write to the teacher…'} />
          <button disabled={!text.trim() || act.busy === 'send'} onClick={send}>{act.busy === 'send' ? 'Sending…' : 'Send to the teacher'}</button>
          {act.error && <p className="note bad small" role="alert">{act.error}</p>}
          <small className="muted">By voice, Guru reads your message back and sends it only after you say yes.</small>
        </div>
        <div className="card">
          <h3>Announcements</h3>
          {d.announcements.length === 0 && <p className="muted small">No announcements.</p>}
          {d.announcements.map((a, i) => <p key={i} className="small">{a.kind === 'exam' ? '📝' : a.kind === 'homework' ? '📚' : '📌'} {a.text}{a.from ? <span className="muted"> · {a.from}</span> : null}</p>)}
        </div>
      </div>
      <div className="card">
        <h3>Conversation history</h3>
        {d.messages.length === 0 && <p className="muted small">No messages yet.</p>}
        <div className="transcript">{d.messages.map((m) => (
          <p key={m.id} className={m.direction === 'to_teacher' ? 'student' : 'guru'}>
            <b>{m.direction === 'to_teacher' ? 'You' : (m.teacher || 'Teacher')}:</b> {m.text} <span className="muted small">· {m.when}{m.kind && m.kind !== 'information' ? ` · ${m.kind}` : ''}{m.direction === 'to_teacher' ? ` · ${m.status}` : ''}</span>
          </p>))}</div>
      </div>
    </div>
  )
}

// ---- 7. achievements

export function Achievements({ user, childId, agent, refreshKey }) {
  const [d, err] = useChild(user, childId, 'achievements', refreshKey)
  if (err) return <div className="page"><p className="note bad">{err}</p></div>
  if (!d) return <p className="muted page">Loading…</p>
  return (
    <div className="page parent-portal">
      <Head title={`${d.child}'s achievements`} hint={d.note} agent={agent} user={user} say={d.say} />
      <div className="grid four">
        <div className="stat"><b>{d.mastered.length}</b><small>concepts mastered</small></div>
        <div className="stat"><b>{d.mistakes_fixed.length}</b><small>old mistakes fixed</small></div>
        <div className="stat"><b>{d.improved.length}</b><small>topics improved (3 weeks)</small></div>
        <div className="stat"><b>{d.homework_consistency.on_time}</b><small>homework on time</small></div>
      </div>
      <div className="grid two">
        <div className="card"><h3>Milestones</h3>
          {d.milestones.length === 0 && <p className="muted small">Milestones appear as your child makes real progress.</p>}
          {d.milestones.map((m, i) => <p key={i} className="small">🎉 {m.text} <span className="muted">· {m.when}</span></p>)}
          {d.improved.map((x) => <p key={x.name} className="small">📈 {x.name}: {pct(x.from)} → {pct(x.to)}</p>)}
        </div>
        <div className="card"><h3>Kind words from the teacher</h3>
          {d.teacher_praise.length === 0 && <p className="muted small">—</p>}
          {d.teacher_praise.map((p, i) => <p key={i} className="small">“{p.text}” <span className="muted">{p.from} · {p.when}</span></p>)}
          <h4>Next goal</h4><p className="small">{d.next_goal?.name} <span className="muted">· {d.next_goal?.why}</span></p>
        </div>
      </div>
    </div>
  )
}

// ---- profile & settings (and Basic Phone Mode for parents)

function ParentPhone({ agent, user }) {
  const [call, setCall] = useState(null)
  const [log, setLog] = useState([])
  const [digits, setDigits] = useState('')
  const speak = (s) => agent?.speak?.({ say: s.speak || s.say, lang: s.lang })
  const step = async (body) => {
    const r = await api.post('/api/ivr/parent/sim', { call_id: call?.call_id, ...body })
    setCall(r.end ? null : r); setDigits('')
    setLog((l) => [...l, ...(body.digits || body.speech ? [{ who: 'caller', text: body.speech || body.digits }] : []), { who: 'ivr', text: r.say }])
    speak(r)
  }
  const dial = async () => { setLog([]); const r = await api.post('/api/ivr/parent/sim', {}); setCall(r); setLog([{ who: 'ivr', text: r.say }]); speak(r) }
  const press = (k) => {
    const d = digits + k
    setDigits(d)
    if ((call?.expect?.digits && d.length >= call.expect.digits) || k === '#') step({ digits: d.replace('#', '') })
  }
  useEffect(() => {
    if (!call) return undefined
    agent?.setLocalHandler?.((t) => step({ speech: t }).then(() => ({ say: '' })))
    return () => agent?.setLocalHandler?.(null)
  }, [call?.call_id])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="card mode-card">
      <h3>📞 Basic phone (no smartphone needed)</h3>
      <p className="small">Call the school's Pramāṇa parent number from any phone, press 1 for Hindi or 2 for English, then hear this week's report,
        homework, attendance or a home activity, or leave a message for the teacher. Try it here:</p>
      <div className="phone">
        <div className="phone-screen">{log.slice(-3).map((l, i) => <p key={i} className={`small ${l.who}`}>{l.who === 'caller' ? '☎ ' : ''}{l.text}</p>)}{!call && <p className="muted small">Not on a call.</p>}<code>{digits}</code></div>
        <div className="keypad">{['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'].map((k) => <button key={k} className="ghost" onClick={() => press(k)} disabled={!call}>{k === '*' ? '✱' : k}</button>)}</div>
        <div className="row">{call ? <button className="ghost small" onClick={() => step({ digits: '0' })}>Hang up</button> : <button onClick={dial}>Call the parent line</button>}</div>
      </div>
      <small className="muted">Telephony webhook: POST {location.origin}/api/ivr/parent/twilio · {user.name} is recognised by the phone number saved above.</small>
    </div>
  )
}

export function ParentSettings({ user, kids, agent, onEditProfile, onLinked }) {
  const [phone, setPhone] = useState('')
  const [saved, setSaved] = useState(false)
  const act = useAction()
  const save = () => act.run('phone', async () => { await api.post(`/api/family/${user.id}/phone`, { phone }); setSaved(true) })
  return (
    <div className="page parent-portal">
      <Head title="Profile & settings" agent={agent} user={user} />
      <div className="grid two">
        <div className="card">
          <h3>{user.name}</h3>
          <p className="small">Language: <b>{user.language}</b> · Guru answers in the language you speak.</p>
          <p className="small">Children: {kids.map((k) => k.name).join(', ') || 'none linked yet'}</p>
          <button className="ghost small" onClick={onEditProfile}>Edit profile and language</button>
        </div>
        <div className="card">
          <h3>Phone number</h3>
          <p className="small muted">So the parent phone line recognises you without a code.</p>
          <div className="row"><input value={phone} inputMode="tel" onChange={(e) => { setPhone(e.target.value); setSaved(false) }} placeholder="10-digit mobile number" />
            <button disabled={phone.replace(/\D/g, '').length < 10} onClick={save}>Save</button></div>
          {saved && <p className="note info small">Saved.</p>}
          {act.error && <p className="note bad small" role="alert">{act.error}</p>}
          <p className="small muted">SMS / WhatsApp notifications will need your consent and are planned for later.</p>
        </div>
      </div>
      <LinkMore user={user} onLinked={onLinked} />
      <ParentPhone agent={agent} user={user} />
    </div>
  )
}

function LinkMore({ user, onLinked }) {
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [res, setRes] = useState(null)
  const act = useAction()
  const go = () => act.run('link', async () => { const r = await api.post(`/api/family/${user.id}/link`, { child_name: name, code }); setRes(r); if (r.status === 'linked') onLinked?.(r.student) })
  return (
    <div className="card">
      <h3>Link another child</h3>
      <div className="row wrap"><input value={name} onChange={(e) => setName(e.target.value)} placeholder="Child's name" />
        <input value={code} maxLength={4} inputMode="numeric" onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} placeholder="School code" />
        <button disabled={(!name.trim() && code.length !== 4) || act.busy === 'link'} onClick={go}>Link</button></div>
      {act.error && <p className="note bad small" role="alert">{act.error}</p>}
      {res && <p className={`note ${res.ok ? 'info' : 'bad'} small`}>{res.status === 'linked' ? `${res.student.name} linked.` : res.message}</p>}
    </div>
  )
}

// ---- shared: which children this parent may see

export function useKids(user, refreshKey) {
  const [kids, setKids] = useState(null)
  const load = useCallback(() => api.get(`/api/agent/parent/${user.id}/children`).then(setKids).catch(() => setKids([])), [user.id])
  useEffect(() => { load() }, [load, refreshKey])
  return [kids, load]
}

// ---- the portal's pages, behind the child-linking step

export const PARENT_PAGES = ['overview', 'pjourney', 'attendance', 'homelearn', 'messages', 'achievements', 'settings']

export function ParentArea({ page, user, childId, setChildId, agent, setPage, refreshKey, onEditProfile }) {
  const [kids, reload] = useKids(user, refreshKey)
  useEffect(() => { if (kids?.length && !kids.some((k) => k.id === childId)) setChildId(kids[0].id) }, [kids])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!kids) return <p className="muted page">Loading…</p>
  const onLinked = (s) => { reload(); setChildId(s.id); setPage('overview') }
  if (page === 'settings') return <ParentSettings user={user} kids={kids} agent={agent} onEditProfile={onEditProfile} onLinked={onLinked} />
  if (!kids.length) return <LinkChild user={user} agent={agent} onLinked={onLinked} />
  if (!childId || !kids.some((k) => k.id === childId)) return <p className="muted page">Loading…</p>
  const p = { user, childId, kids, setChildId, agent, setPage, refreshKey }
  if (page === 'overview') return <Overview {...p} />
  if (page === 'pjourney') return <ParentJourney {...p} />
  if (page === 'attendance') return <AttendanceHomework {...p} />
  if (page === 'homelearn') return <HomeLearning {...p} />
  if (page === 'messages') return <Communication {...p} />
  if (page === 'achievements') return <Achievements {...p} />
  return null
}
