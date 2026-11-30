import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import TeachCard from '../TeachCard.jsx'
import { cacheMedia, check, downloadPack, enqueue, getPack, queue, syncNow } from '../offline/store.js'

// Low-Resource Learning Mode: one platform, four ways in. Every control here is also a voice command, and the main
// ones work from ANY screen (the app opens this page and runs them):
//   Shared device  "is tablet ko Class 6 ke liye set karo", "Main Diya hoon", "ab Kabir ki baari", "next student",
//                  "group mein Aarav, Diya aur Kabir hain", "har ek ka chhota test lo", "class session 4821 join karo"
//   Classroom      "Aaj class 6 ko fractions padhana hai" (opens Classroom mode)
//   Offline        "class ke liye offline download karo", "offline practice", "offline quiz", "sync karo"
//   Basic phone    "phone mode kholo", then answer the simulated call by voice or keypad

const DEVICE_KEY = 'pramana.device'
export function currentDevice() { try { return JSON.parse(localStorage.getItem(DEVICE_KEY) || 'null') } catch { return null } }
const first = (n) => (n || '').replace(' (demo)', '').split(' ')[0]

function SharedDevice({ user, onSwitchStudent, agent, intent }) {
  const [classes, setClasses] = useState([])
  const [dev, setDev] = useState(currentDevice())
  const [info, setInfo] = useState(null)
  const [cls, setCls] = useState('')
  const load = useCallback(() => { if (dev) api.get(`/api/school/devices/${dev.id}`).then(setInfo).catch(() => setInfo(null)) }, [dev])
  useEffect(() => { api.get('/api/school/classes').then((r) => { setClasses(r); if (r[0]) setCls(r[0].id) }).catch(() => {}); load() }, [load])
  const register = async (classId = cls) => {
    const d = await api.post('/api/school/devices', { name: 'Shared tablet', class_id: classId || null })
    localStorage.setItem(DEVICE_KEY, JSON.stringify({ id: d.id, class_id: d.class_id }))
    setDev({ id: d.id, class_id: d.class_id }); return d
  }
  const forget = () => { localStorage.removeItem(DEVICE_KEY); setDev(null); setInfo(null) }
  const switchTo = async (body) => { const u = await api.post(`/api/school/devices/${dev.id}/switch`, body); onSwitchStudent(u); return u }
  const pickClass = (args) => classes.find((k) => (args || '').toLowerCase().includes(k.name.toLowerCase()) || new RegExp(`\\b${k.grade}\\b`).test(args || ''))
  useEffect(() => { if (intent?.id === 'shared_device_on') register(pickClass(intent.args)?.id || cls) }, [intent, classes])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => agent?.registerActions?.([
    { id: 'shared_device_off', label: 'Stop using this device as a shared device', keywords: ['stop', 'shared', 'forget', 'device'], run: forget },
  ]), [agent])  // eslint-disable-line react-hooks/exhaustive-deps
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
          <p className="small">Shared tablet{info?.class_name ? ` for ${info.class_name}` : ''}. Tap a name or say “Main … hoon”.</p>
          <div className="row wrap">{(info?.roster || []).map((s) => (
            <button key={s.id} className={`small ${info.current_student === s.id ? '' : 'ghost'}`} onClick={() => switchTo({ student_id: s.id })}>{s.name}</button>
          ))}</div>
          <div className="row"><button className="ghost small" onClick={() => switchTo({ text: 'next student' })}>Next student</button>
            <button className="ghost small" onClick={forget}>Stop sharing this device</button></div>
          {info?.recent?.length > 0 && <small className="muted">Recently: {info.recent.slice(0, 6).map((r) => r.name).join(', ')}</small>}
        </>
      )}
      <small className="muted">Signed in as {user.name}.</small>
    </div>
  )
}

// 3-5 students on one tablet, taking turns; or a short test for each of them. Everyone's answers go to their own profile.
function GroupPractice({ user, agent, intent, lang }) {
  const dev = currentDevice()
  const owner = dev ? `device:${dev.id}` : `user:${user.id}`
  const [roster, setRoster] = useState([])
  const [chosen, setChosen] = useState([])
  const [concepts, setConcepts] = useState([])
  const [form, setForm] = useState({ concept: 'm-frac-add', mode: 'practice' })
  const [g, setG] = useState(null)
  const [ans, setAns] = useState('')
  const speak = (t) => agent?.speak?.({ say: t, lang })
  useEffect(() => {
    (dev ? api.get(`/api/school/devices/${dev.id}`).then((d) => d.roster) : api.get('/api/students')).then((r) => setRoster(r || [])).catch(() => {})
    api.get('/api/guru/curriculum').then((c) => setConcepts(c.concepts)).catch(() => {})
    api.get(`/api/school/groups/${encodeURIComponent(owner)}`).then(setG).catch(() => {})
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  const say = async (text) => {
    const r = await api.post(`/api/school/groups/${encodeURIComponent(owner)}/say`, { text, lang, device_id: dev?.id || null })
    setG(r.ended ? null : r); return r
  }
  const start = async () => {
    const r = await api.post(`/api/school/groups/${encodeURIComponent(owner)}/start`, { student_ids: chosen, concept: form.concept, mode: form.mode, lang })
    setG(r); speak(`${first(r.current.name)}, ${lang === 'en' ? 'first question' : 'pehla sawaal'}: ${r.question}`)
  }
  const submit = async (text = ans) => { if (!text) return; const r = await say(text); setAns(''); speak(r.say) }
  useEffect(() => { if (intent?.id === 'group_practice' || intent?.id === 'group_test') say(intent.args || (intent.id === 'group_test' ? 'group test' : 'group practice')).then((r) => speak(r.say)) }, [intent])  // eslint-disable-line react-hooks/exhaustive-deps
  // while a group session runs, everything said on this screen is a group command or the current student's answer
  useEffect(() => {
    if (!g) return undefined
    agent?.setLocalHandler?.((text) => say(text).then((r) => ({ say: r.say })))
    agent?.setPageContext?.({ screen: 'group_practice', current_student: g.current?.name })
    return () => { agent?.setLocalHandler?.(null); agent?.setPageContext?.(null) }
  }, [agent, g?.current?.id, !!g])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="card mode-card">
      <h3>🧑‍🤝‍🧑 Group practice <small className="muted">3-5 students take turns on one tablet</small></h3>
      {!g ? (
        <>
          <p className="small">Say “Group mein Aarav, Diya aur Kabir hain, fractions practice karo” or “har ek ka chhota test lo”, or pick below.
            Each student gets questions at their own level; friends can help, the named student answers.</p>
          <div className="row wrap">{roster.slice(0, 40).map((s) => (
            <label key={s.id} className="check-row"><input type="checkbox" checked={chosen.includes(s.id)}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, s.id] : chosen.filter((x) => x !== s.id))} /><small>{s.name}</small></label>
          ))}</div>
          <div className="row wrap">
            <select value={form.concept} onChange={(e) => setForm({ ...form, concept: e.target.value })}>{concepts.filter((c) => c.id !== 'm-arith').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            <select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}><option value="practice">Practice (with help)</option><option value="assessment">Short test for each</option></select>
            <button onClick={start} disabled={!chosen.length}>Start</button>
          </div>
        </>
      ) : (
        <>
          <div className="row wrap">{g.members.map((m) => <span key={m.id} className={`chip ${g.current?.id === m.id ? 'up' : ''}`}>{first(m.name)} {m.score}/{m.answered}</span>)}</div>
          {g.done ? <p className="note info">Finished. Everyone's results are saved to their own profile.</p> : (
            <>
              <p><b>{first(g.current?.name)}'s turn:</b> {g.question} <button className="ghost small" onClick={() => speak(g.question)}>🔊</button></p>
              <div className="row"><input value={ans} onChange={(e) => setAns(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()} placeholder={`${first(g.current?.name)}'s answer`} />
                <button onClick={() => submit()}>Answer</button><button className="ghost" onClick={() => submit('skip')}>Skip</button>
                {g.mode === 'practice' && <button className="ghost" onClick={() => submit('hint')}>Hint</button>}</div>
            </>
          )}
          <button className="ghost small" onClick={() => say('group khatam').then((r) => speak(r.say))}>End</button>
        </>
      )}
    </div>
  )
}

// A group tablet answering the teacher's Classroom Mode question (code shown on the projector).
function JoinClass({ agent, intent, lang }) {
  const [code, setCode] = useState('')
  const [live, setLive] = useState(null)
  const [who, setWho] = useState('Group 1')
  const [ans, setAns] = useState('')
  const [msg, setMsg] = useState('')
  const speak = (t) => agent?.speak?.({ say: t, lang })
  const join = async (c = code) => {
    try { const r = await api.get(`/api/school/live/join/${c}`); setLive(r); setCode(c); speak(r.question); setMsg('') } catch (e) { setMsg('No class session with that code.') }
  }
  const send = async (whoText = who, answer = ans) => {
    try { const r = await api.post(`/api/school/live/${encodeURIComponent(live.owner)}/answer`, { who: whoText, answer }); setLive(r); setAns(''); setMsg(`Sent for ${r.recorded.join(', ')}.`); speak('Sent to the teacher.') }
    catch (e) { setMsg(e.message) }
  }
  useEffect(() => { const m = (intent?.args || '').match(/\d{4}/); if (intent?.id === 'join_class' && m) join(m[0]) }, [intent])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!live) return undefined
    agent?.setLocalHandler?.((text) => {
      const m = text.match(/^(.*?)\s*(?:says?|ne kaha|ka jawab|:)\s*(.+)$/i)
      if (/\d/.test(text)) return send(m ? m[1] || who : who, m ? m[2] : text).then(() => ({ say: '' }))
      if (/refresh|naya sawaal|new question|update/i.test(text)) return join(code).then(() => ({ say: '' }))
      return null
    })
    return () => agent?.setLocalHandler?.(null)
  }, [agent, live?.round])  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="card mode-card">
      <h3>🔗 Join the class session <small className="muted">a group tablet answers the teacher's question</small></h3>
      {!live ? (
        <div className="row"><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="4-digit code from the screen" style={{ width: 180 }} />
          <button onClick={() => join()} disabled={code.length !== 4}>Join</button></div>
      ) : (
        <>
          <p><b>{live.concept_name}</b> · question {live.round}: {live.question} <button className="ghost small" onClick={() => join(code)}>↻</button></p>
          <div className="row wrap"><input value={who} onChange={(e) => setWho(e.target.value)} placeholder="Group name or student names" />
            <input value={ans} onChange={(e) => setAns(e.target.value)} placeholder="Answer" style={{ width: 110 }} /><button onClick={() => send()} disabled={!ans}>Send</button></div>
          <small className="muted">Or say: “Aarav aur Diya ka jawab 3 by 4”, “Group 2 says 50”.</small>
        </>
      )}
      {msg && <p className="small muted">{msg}</p>}
    </div>
  )
}

function OfflineCard({ role, student, agent, intent }) {
  const dev = currentDevice()
  const [pack, setPack] = useState(student ? getPack(student.id) : null)
  const [pending, setPending] = useState(queue().length)
  const [busy, setBusy] = useState('')
  const [classes, setClasses] = useState([])
  const [cls, setCls] = useState(dev?.class_id || '')
  const [concept, setConcept] = useState(null)
  const [mode, setMode] = useState('practice')
  const [idx, setIdx] = useState(0)
  const [ans, setAns] = useState('')
  const [res, setRes] = useState(null)
  const [quiz, setQuiz] = useState({ score: 0, done: 0 })
  const [online, setOnline] = useState(navigator.onLine)
  const handler = useRef(null)
  useEffect(() => {
    const on = () => { setOnline(true); syncNow().then(() => setPending(queue().length)).catch(() => {}) }
    const off = () => setOnline(false)
    window.addEventListener('online', on); window.addEventListener('offline', off)
    if (role === 'teacher' || dev) api.get('/api/school/classes').then((r) => { setClasses(r); if (!cls && r[0]) setCls(r[0].id) }).catch(() => {})
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  const lang = pack?.lang || 'en'
  const speak = (t) => agent?.speak?.({ say: t, lang })
  const download = async (forClass = false) => {
    setBusy('dl')
    try {
      const r = forClass ? await downloadPack(null, cls) : await downloadPack(student.id)
      const p = getPack(student?.id) || getPack(r.firstId)
      if (student) setPack(getPack(student.id))
      const m = await cacheMedia(p?.media || [])
      speak(`Downloaded ${r.concepts} topics for ${r.students} student${r.students > 1 ? 's' : ''}${m.files ? `, and ${m.files} files` : ''}, about ${r.size + m.kb} kilobytes.`)
    } catch (e) { speak('Download failed. Please try again when the internet is better.') } finally { setBusy('') }
  }
  const sync = async () => { setBusy('sync'); try { const r = await syncNow(); setPending(queue().length); speak(`Synced ${r.synced || 0} answers.`) } catch { speak('Still offline; I will sync when the internet is back.') } finally { setBusy('') } }
  const c = pack?.concepts.find((x) => x.id === concept)
  const items = c ? (mode === 'quiz' ? c.quiz : c.problems) : []
  const item = items[idx % Math.max(1, items.length)]
  const submit = (text = ans) => {
    if (!item) return null
    const r = check(item, text)
    if (r.unreadable) { setRes(r); return 'I could not read a number. Try again.' }
    enqueue({ student_id: student.id, problem: item.problem, answer: text })
    setPending(queue().length)
    if (mode === 'quiz') {
      const q = { score: quiz.score + (r.correct ? 1 : 0), done: quiz.done + 1 }
      setQuiz(q); setAns(''); setRes(null)
      if (q.done >= items.length) { const say = `Quiz finished: ${q.score} out of ${items.length}. It will sync when you are online.`; setRes({ quizDone: true, ...q }); speak(say); return say }
      setIdx((i) => i + 1)
      const say = `Noted. Next: ${items[(idx + 1) % items.length].text}`
      speak(say); return say
    }
    setRes(r)
    const say = r.correct ? 'Correct! Well done.' : `Not quite. ${r.remedy || r.solution}`
    speak(say); return say
  }
  const next = () => { setIdx((i) => i + 1); setAns(''); setRes(null) }
  const startTopic = (id, m = 'practice') => { setConcept(id); setMode(m); setIdx(0); setRes(null); setQuiz({ score: 0, done: 0 }) }
  // cached doubts: "why?", "what is...?", "cricket example", "common mistake"
  const faq = (text) => {
    if (!c) return null
    const words = text.toLowerCase().split(/\s+/)
    const hit = c.faq.map((f) => ({ f, n: f.keys.filter((k) => words.some((w) => w.startsWith(k) || k.startsWith(w) && w.length > 3)).length })).sort((a, b) => b.n - a.n)[0]
    return hit && hit.n ? hit.f.a : null
  }
  useEffect(() => {
    if (!intent) return
    if (intent.id === 'offline_download') download(role === 'teacher' || /class|sab|everyone|poori/i.test(intent.args || ''))
    if (intent.id === 'offline_sync') sync()
    if ((intent.id === 'offline_practice' || intent.id === 'offline_quiz') && pack) {
      const k = pack.concepts.find((x) => (intent.args || '').toLowerCase().includes(x.name.toLowerCase().split(' ')[0])) || pack.concepts[0]
      startTopic(k.id, intent.id === 'offline_quiz' ? 'quiz' : 'practice')
    }
  }, [intent])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!concept) return undefined
    agent?.setLocalHandler?.((text) => {
      const h = handler.current?.(text)
      if (h) return h
      if (/\b(next|agla|aage)\b/i.test(text) && mode !== 'quiz') { next(); return Promise.resolve({ say: items[(idx + 1) % items.length].text }) }
      if (/\b(hint|madad)\b/i.test(text) && mode !== 'quiz') return Promise.resolve({ say: item.hint })
      if (/\b(solution|answer batao|kaise)\b/i.test(text) && mode !== 'quiz') return Promise.resolve({ say: item.solution })
      if (/\b(repeat|phir se|dobara)\b/i.test(text)) return Promise.resolve({ say: item.text })
      if (/\d|\bby\b|bata|half|aadha|\b(ek|do|teen|char|chaar|paanch|one|two|three|four|five)\b/i.test(text)) return Promise.resolve({ say: submit(text) || '' })
      const a = faq(text)
      return a ? Promise.resolve({ say: a }) : null
    })
    return () => agent?.setLocalHandler?.(null)
  }, [agent, concept, idx, mode, item])  // eslint-disable-line react-hooks/exhaustive-deps
  const register = (fn) => { handler.current = fn; return () => { if (handler.current === fn) handler.current = null } }
  return (
    <div className="card mode-card">
      <h3>📶 Offline <small className="muted">{online ? 'online' : 'offline now'} · {pending} answer{pending === 1 ? '' : 's'} waiting to sync</small></h3>
      <p className="small">Download once while you have internet. Lessons with pictures, practice, quizzes, answers to common doubts, and the
        class's audio, video and (compressed) slide images then work offline. Answers sync automatically when the internet returns.
        Full AI conversation needs internet.</p>
      <div className="row wrap">
        {student && <button onClick={() => download(false)} disabled={busy === 'dl' || !online}>{busy === 'dl' ? 'Downloading…' : pack ? 'Update my download' : 'Download for me'}</button>}
        {(role === 'teacher' || dev) && classes.length > 0 && (<>
          <select value={cls} onChange={(e) => setCls(e.target.value)}>{classes.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</select>
          <button className={student ? 'ghost' : ''} onClick={() => download(true)} disabled={busy === 'dl' || !online}>Download for the whole class</button>
        </>)}
        <button className="ghost" onClick={sync} disabled={!pending || !online}>Sync now</button>
      </div>
      {pack && <small className="muted">Downloaded {new Date(pack.generated_at * 1000).toLocaleDateString()} · {pack.concepts.length} topics</small>}
      {student && pack && !concept && <div className="row wrap">{pack.concepts.map((k) => (
        <span key={k.id} className="row"><button className="ghost small" onClick={() => startTopic(k.id)}>{k.name}</button>
          <button className="ghost small" onClick={() => startTopic(k.id, 'quiz')}>quiz</button></span>
      ))}</div>}
      {c && item && (
        <div>
          <div className="row"><b className="grow">{c.name} · {mode === 'quiz' ? `quiz ${quiz.done + 1}/${items.length}` : 'practice'}</b><button className="ghost small" onClick={() => setConcept(null)}>Change topic</button></div>
          {mode !== 'quiz' && <TeachCard card={c.card} speak={speak} register={register} />}
          {!res?.quizDone && <>
            <p><b>{item.text}</b> <button className="ghost small" onClick={() => speak(item.text)}>🔊</button></p>
            <div className="row"><input value={ans} onChange={(e) => setAns(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()} placeholder="Your answer" />
              <button onClick={() => submit()}>{mode === 'quiz' ? 'Submit' : 'Check'}</button>
              {mode !== 'quiz' && <><button className="ghost" onClick={() => speak(item.hint)}>Hint</button><button className="ghost" onClick={next}>Next</button></>}</div>
          </>}
          {res && !res.unreadable && !res.quizDone && <p className={`note ${res.correct ? 'info' : 'try'} small`}>{res.correct ? '✓ Correct' : `Let's try another way. ${res.misconception ? res.misconception + '. ' : ''}${res.remedy || res.solution}`}</p>}
          {res?.quizDone && <p className="note info">Quiz finished: {res.score} out of {items.length}.</p>}
          {res?.unreadable && <p className="note warn small">I couldn't read a number.</p>}
          {mode !== 'quiz' && <small className="muted">Offline doubts: ask “why?”, “what is this?”, “cricket example”, “common mistake”.</small>}
        </div>
      )}
    </div>
  )
}

function PhoneSim({ agent, classId, intent, isTeacher }) {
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
  useEffect(() => { if (classId && isTeacher) api.get(`/api/ivr/codes/${classId}`).then(setCodes).catch(() => {}) }, [classId, isTeacher])   // link codes: teachers only
  useEffect(() => { if (intent?.id === 'phone_call') dial() }, [intent])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!call) return undefined
    agent?.setLocalHandler?.((text) => (/\b(hang up|end call|phone band|call khatam)\b/i.test(text) ? step({ digits: '0' }).then(() => ({ say: '' }))
      : step({ speech: text }).then(() => ({ say: '' }))))
    return () => agent?.setLocalHandler?.(null)
  }, [agent, call?.call_id])  // eslint-disable-line react-hooks/exhaustive-deps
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

export default function Modes({ role, user, agent, setPage, onSwitchStudent, student, intent }) {
  const [classes, setClasses] = useState([])
  useEffect(() => { api.get('/api/school/classes').then(setClasses).catch(() => {}) }, [])
  const lang = user.language === 'en' ? 'en' : 'hinglish'
  return (
    <div className="page modes">
      <h1>Low-resource modes</h1>
      <p className="lead">One learning platform, four ways to reach it: students sharing a tablet, only the teacher having a device, no internet,
        or a family with just a basic phone. Every control here also works by voice, from any screen.</p>
      <div className="grid two">
        <div className="card mode-card">
          <h3>🧑‍🏫 Classroom mode <small className="muted">one teacher device for 30-50 students</small></h3>
          <p className="small">Guru explains with pictures on your screen or projector, asks the whole class, and records each student's answer when you
            say who answered. Group tablets can join with the code on the screen. Say: “Aaj class 6 ko fractions padhana hai”.</p>
          <button onClick={() => setPage('classmode')}>{role === 'teacher' ? 'Open classroom mode' : 'Open classroom screen'}</button>
        </div>
        <SharedDevice user={user} onSwitchStudent={onSwitchStudent} agent={agent} intent={intent} />
        <GroupPractice user={user} agent={agent} intent={intent} lang={lang} />
        <JoinClass agent={agent} intent={intent} lang={lang} />
        <OfflineCard role={role} student={student} agent={agent} intent={intent} />
        <PhoneSim agent={agent} classId={classes[0]?.id} intent={intent} isTeacher={role === 'teacher'} />
      </div>
    </div>
  )
}
