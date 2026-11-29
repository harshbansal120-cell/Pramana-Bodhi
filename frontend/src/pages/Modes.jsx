import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import TeachCard from '../TeachCard.jsx'
import { check, downloadPack, getPack, enqueue, queue, syncNow } from '../offline/store.js'

// Low-Resource Learning Mode: one platform, four ways in. Every control here is also a voice command:
//   Shared device  "is tablet ko Class 6 ke liye set karo", "Main Diya hoon", "ab Kabir ki baari", "next student"
//   Classroom      "Aaj class 6 ko fractions padhana hai" (opens Classroom mode)
//   Offline        "offline ke liye lessons download karo", "offline practice shuru karo", "sync karo"
//   Basic phone    "phone mode kholo", then answer the simulated call by voice or keypad

const DEVICE_KEY = 'pramana.device'

export function currentDevice() { try { return JSON.parse(localStorage.getItem(DEVICE_KEY) || 'null') } catch { return null } }

function SharedDevice({ role, user, onSwitchStudent, agent }) {
  const [classes, setClasses] = useState([])
  const [dev, setDev] = useState(currentDevice())
  const [info, setInfo] = useState(null)
  const [cls, setCls] = useState('')
  const load = useCallback(() => { if (dev) api.get(`/api/school/devices/${dev.id}`).then(setInfo).catch(() => setInfo(null)) }, [dev])
  useEffect(() => { api.get('/api/school/classes').then((r) => { setClasses(r); if (r[0]) setCls(r[0].id) }); load() }, [load])
  const register = async (classId = cls) => {
    const d = await api.post('/api/school/devices', { name: 'Shared tablet', class_id: classId || null })
    localStorage.setItem(DEVICE_KEY, JSON.stringify({ id: d.id, class_id: d.class_id }))
    setDev({ id: d.id, class_id: d.class_id }); return d
  }
  const forget = () => { localStorage.removeItem(DEVICE_KEY); setDev(null); setInfo(null) }
  const switchTo = async (body) => { const u = await api.post(`/api/school/devices/${dev.id}/switch`, body); onSwitchStudent(u); return u }
  useEffect(() => agent?.registerActions?.([
    { id: 'shared_device_on', label: 'Set up this tablet as a shared device for a class', keywords: ['shared', 'tablet', 'device', 'set', 'class'],
      run: (args) => { const c = classes.find((k) => (args || '').toLowerCase().includes(k.grade) || (args || '').toLowerCase().includes(k.name.toLowerCase())); register(c?.id || cls) } },
    { id: 'shared_device_off', label: 'Stop using this device as a shared device', keywords: ['stop', 'shared', 'forget', 'device'], run: forget },
  ]), [agent, classes, cls])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="card mode-card">
      <h3>👥 Shared device <small className="muted">many students, one tablet, separate records</small></h3>
      {!dev ? (
        <>
          <p className="small">Register this tablet to a class. Students then switch by saying their name: “Main Diya hoon”, “ab Kabir ki baari”.
            Each student's progress stays in their own profile.</p>
          <div className="row"><select value={cls} onChange={(e) => setCls(e.target.value)}>
            <option value="">No class (all students)</option>{classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            <button onClick={() => register()}>Use this tablet as shared</button></div>
        </>
      ) : (
        <>
          <p className="small">This tablet is shared{info?.class_name ? ` by ${info.class_name}` : ''}. Tap a name or say “Main … hoon”.</p>
          <div className="row wrap">{(info?.roster || []).map((s) => (
            <button key={s.id} className={`small ${info.current_student === s.id ? '' : 'ghost'}`} onClick={() => switchTo({ student_id: s.id })}>{s.name}</button>
          ))}</div>
          <div className="row"><button className="ghost small" onClick={() => switchTo({ text: 'next student' })}>Next student</button>
            <button className="ghost small" onClick={forget}>Stop sharing this device</button></div>
          {info?.recent?.length > 0 && <small className="muted">Recently: {info.recent.slice(0, 6).map((r) => r.name).join(', ')}</small>}
        </>
      )}
      {role === 'student' && <small className="muted">Signed in as {user.name}.</small>}
    </div>
  )
}

function OfflinePractice({ student, agent }) {
  const [pack, setPack] = useState(getPack(student?.id))
  const [pending, setPending] = useState(queue().length)
  const [busy, setBusy] = useState('')
  const [concept, setConcept] = useState(null)
  const [idx, setIdx] = useState(0)
  const [ans, setAns] = useState('')
  const [res, setRes] = useState(null)
  const [online, setOnline] = useState(navigator.onLine)
  const handler = useRef(null)
  useEffect(() => {
    const on = () => { setOnline(true); syncNow().then(() => setPending(queue().length)).catch(() => {}) }
    const off = () => setOnline(false)
    window.addEventListener('online', on); window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  const speak = (t) => agent?.speak?.({ say: t, lang: pack?.lang || 'en' })
  const download = async () => { setBusy('dl'); try { const r = await downloadPack(student.id); setPack(getPack(student.id)); speak(`Downloaded ${r.concepts} topics for offline use.`) } finally { setBusy('') } }
  const sync = async () => { setBusy('sync'); try { const r = await syncNow(); setPending(queue().length); speak(`Synced ${r.synced || 0} answers.`) } catch (e) { speak('Still offline; I will sync when the internet is back.') } finally { setBusy('') } }
  const c = pack?.concepts.find((x) => x.id === concept)
  const item = c?.problems[idx % c.problems.length]
  const submit = (text = ans) => {
    if (!item) return null
    const r = check(item, text)
    if (r.unreadable) { setRes(r); return 'I could not read a number. Try again.' }
    enqueue({ student_id: student.id, problem: item.problem, answer: text })
    setPending(queue().length)
    setRes(r)
    const say = r.correct ? 'Correct! Well done.' : `Not quite. ${r.remedy || r.solution}`
    speak(say)
    return say
  }
  const next = () => { setIdx((i) => i + 1); setAns(''); setRes(null) }
  // voice while practising offline (works without the server; the browser's speech may itself need internet)
  useEffect(() => {
    if (!concept) return undefined
    agent?.setLocalHandler?.((text) => {
      const h = handler.current?.(text)
      if (h) return h
      if (/\b(next|agla|aage)\b/i.test(text)) { next(); return Promise.resolve({ say: c.problems[(idx + 1) % c.problems.length].text }) }
      if (/\b(hint|madad)\b/i.test(text)) return Promise.resolve({ say: item.hint })
      if (/\b(solution|answer batao|kaise)\b/i.test(text)) return Promise.resolve({ say: item.solution })
      if (/\b(repeat|phir se|dobara)\b/i.test(text)) return Promise.resolve({ say: item.text })
      if (/\d|by|bata|half|aadha|\b(ek|do|teen|char|chaar|paanch|one|two|three|four|five)\b/i.test(text)) return Promise.resolve({ say: submit(text) || '' })
      return null
    })
    return () => agent?.setLocalHandler?.(null)
  }, [agent, concept, idx, item])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => agent?.registerActions?.([
    { id: 'offline_download', label: 'Download lessons for offline use', keywords: ['download', 'offline', 'lessons', 'internet'], run: download },
    { id: 'offline_sync', label: 'Sync offline answers', keywords: ['sync', 'upload', 'offline', 'answers'], run: sync },
    { id: 'offline_practice', label: 'Start offline practice on a topic', keywords: ['offline', 'practice', 'start'],
      run: (args) => { const k = pack?.concepts.find((x) => (args || '').toLowerCase().includes(x.name.toLowerCase().split(' ')[0])) || pack?.concepts[0]; if (k) setConcept(k.id) } },
  ]), [agent, pack])  // eslint-disable-line react-hooks/exhaustive-deps
  const register = (fn) => { handler.current = fn; return () => { if (handler.current === fn) handler.current = null } }
  if (!student) return null
  return (
    <div className="card mode-card">
      <h3>📶 Offline <small className="muted">{online ? 'online' : 'offline now'} · {pending} answer{pending === 1 ? '' : 's'} waiting to sync</small></h3>
      <p className="small">Download once while you have internet; lessons, pictures and practice then work without it. Answers sync automatically
        when the internet returns. Full AI conversation needs internet; offline you get Guru's designed explanations and checked questions.</p>
      <div className="row wrap">
        <button onClick={download} disabled={busy === 'dl' || !online}>{busy === 'dl' ? 'Downloading…' : pack ? 'Update download' : 'Download for offline'}</button>
        <button className="ghost" onClick={sync} disabled={!pending || !online}>Sync now</button>
        {pack && <small className="muted">Downloaded {new Date(pack.generated_at * 1000).toLocaleDateString()} · {pack.concepts.length} topics</small>}
      </div>
      {pack && !concept && <div className="row wrap">{pack.concepts.map((k) => <button key={k.id} className="ghost small" onClick={() => { setConcept(k.id); setIdx(0) }}>{k.name}</button>)}</div>}
      {c && (
        <div>
          <div className="row"><b className="grow">{c.name}</b><button className="ghost small" onClick={() => setConcept(null)}>Change topic</button></div>
          <TeachCard card={c.card} speak={speak} register={register} />
          <p><b>{item.text}</b> <button className="ghost small" onClick={() => speak(item.text)}>🔊</button></p>
          <div className="row"><input value={ans} onChange={(e) => setAns(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()} placeholder="Your answer" />
            <button onClick={() => submit()}>Check</button><button className="ghost" onClick={() => speak(item.hint)}>Hint</button><button className="ghost" onClick={next}>Next</button></div>
          {res && !res.unreadable && <p className={`note ${res.correct ? 'info' : 'bad'} small`}>{res.correct ? '✓ Correct' : `✗ ${res.misconception ? res.misconception + '. ' : ''}${res.remedy || res.solution}`}</p>}
          {res?.unreadable && <p className="note warn small">I couldn't read a number.</p>}
        </div>
      )}
    </div>
  )
}

function PhoneSim({ agent, classId }) {
  const [call, setCall] = useState(null)
  const [log, setLog] = useState([])
  const [digits, setDigits] = useState('')
  const [codes, setCodes] = useState([])
  const speakStep = (s) => agent?.speak?.({ say: s.speak || s.say, lang: s.lang })
  const step = async (body) => {
    const r = await api.post('/api/ivr/sim', { call_id: call?.call_id, ...body })
    setCall(r.end ? null : r); setLog((l) => [...l, ...(body.digits || body.speech ? [{ who: 'caller', text: body.speech || body.digits }] : []), { who: 'ivr', text: r.say }])
    speakStep(r); setDigits('')
    return r
  }
  const dial = async () => { setLog([]); const r = await api.post('/api/ivr/sim', {}); setCall(r); setLog([{ who: 'ivr', text: r.say }]); speakStep(r) }
  const press = (k) => {
    const d = digits + k
    setDigits(d)
    if (call?.expect?.digits && d.length >= call.expect.digits) step({ digits: d })
    else if (k === '#') step({ digits: d })
  }
  useEffect(() => { if (classId) api.get(`/api/ivr/codes/${classId}`).then(setCodes).catch(() => {}) }, [classId])
  // while a simulated call is on, speech is the caller talking into the phone
  useEffect(() => {
    if (!call) return undefined
    agent?.setLocalHandler?.((text) => (/\b(hang up|end call|phone band|call khatam)\b/i.test(text) ? step({ digits: '0' }).then((r) => ({ say: '' }))
      : step({ speech: text }).then(() => ({ say: '' }))))
    return () => agent?.setLocalHandler?.(null)
  }, [agent, call?.call_id])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => agent?.registerActions?.([
    { id: 'phone_call', label: 'Start a simulated phone call (basic phone mode)', keywords: ['phone', 'call', 'ivr', 'basic'], run: dial },
  ]), [agent])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="card mode-card">
      <h3>📞 Basic phone <small className="muted">learning over a normal call (IVR)</small></h3>
      <p className="small">A student calls the school's number, picks a language, types their 4-digit code (or is recognised by their number),
        hears a question, and answers on the keypad (3 by 4 = 3 ✱ 4 #) or by speaking. Try the flow here:</p>
      <div className="phone">
        <div className="phone-screen">{log.slice(-4).map((l, i) => <p key={i} className={`small ${l.who}`}>{l.who === 'caller' ? '☎ ' : ''}{l.text}</p>)}
          {!call && <p className="muted small">Not on a call.</p>}<code>{digits}</code></div>
        <div className="keypad">{['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'].map((k) => (
          <button key={k} className="ghost" onClick={() => press(k)} disabled={!call}>{k === '*' ? '✱' : k}</button>
        ))}</div>
        <div className="row">{call ? <button className="ghost small" onClick={() => step({ digits: '0' })}>Hang up</button> : <button onClick={dial}>Call Pramana</button>}</div>
      </div>
      <details><summary className="small">Connect a real phone number</summary>
        <p className="small">Point your telephony number's voice webhook (Twilio, or any provider that accepts TwiML) to
          <code> POST {location.origin}/api/ivr/twilio</code>. Students without a registered number use their 4-digit code.</p>
        {codes.length > 0 && <table className="table"><tbody>{codes.map((c) => <tr key={c.student_id}><td>{c.name}</td><td><b>{c.code}</b></td></tr>)}</tbody></table>}
      </details>
    </div>
  )
}

export default function Modes({ role, user, agent, setPage, onSwitchStudent, student }) {
  const [classes, setClasses] = useState([])
  useEffect(() => { api.get('/api/school/classes').then(setClasses).catch(() => {}) }, [])
  useEffect(() => agent?.registerActions?.([
    { id: 'classroom_mode', label: 'Start classroom mode for the whole class', keywords: ['classroom', 'class', 'mode', 'projector', 'whole'], run: () => setPage('classmode') },
  ]), [agent])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="page modes">
      <h1>Low-resource modes</h1>
      <p className="lead">One learning platform, four ways to reach it: when students share a tablet, when only the teacher has a device, when there is
        no internet, and when a family only has a basic phone. Every control here also works by voice.</p>
      <div className="grid two">
        <div className="card mode-card">
          <h3>🧑‍🏫 Classroom mode <small className="muted">one teacher device for 30-50 students</small></h3>
          <p className="small">Guru explains with pictures on your screen or projector, asks the whole class, and records each student's answer when you
            say who answered. Say: “Aaj class 6 ko fractions padhana hai”.</p>
          <button onClick={() => setPage('classmode')}>{role === 'teacher' ? 'Open classroom mode' : 'Open group practice'}</button>
        </div>
        <SharedDevice role={role} user={user} onSwitchStudent={onSwitchStudent} agent={agent} />
        <OfflinePractice student={student} agent={agent} />
        <PhoneSim agent={agent} classId={classes[0]?.id} />
      </div>
    </div>
  )
}
