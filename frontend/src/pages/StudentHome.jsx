import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import { EmptyState, Icon, ProgressChip, niceDate } from '../components/ui.jsx'

// The student's first screen. It answers, in order: Can I ask for help? Where did I leave off? What work is due?
// How am I doing? Everything comes from existing endpoints (today plan, Guru lesson state, journey, curriculum).

const T = {
  en: { morning: 'Good morning', afternoon: 'Good afternoon', evening: 'Good evening', ask: 'Ask Bodhi', askHint: 'Tap the mic and speak in Hindi, English or your language. Or type below.',
    listening: 'Listening… just speak', thinking: 'Thinking…', speaking: 'Speaking… say "stop" to interrupt', tap: 'Tap to talk', stop: 'Stop',
    cont: 'Continue learning', contBtn: 'Continue lesson', start: 'Start your first lesson', startBtn: 'Start learning', due: 'Work to do',
    none: 'No homework right now', noneHint: 'A good time to practise or start something new.', progress: 'My progress', mastered: 'learned', revise: 'to revise', next: 'Next',
    typeHere: 'Type a question…', send: 'Send', overdue: 'Late, still worth doing', dueOn: 'Due', test: 'Test', err: 'Could not load your day.', retry: 'Try again',
    seeAll: 'See all homework', openProgress: 'Open my progress' },
  hi: { morning: 'Suprabhat', afternoon: 'Namaste', evening: 'Shubh sandhya', ask: 'Bodhi se poochho', askHint: 'Mic dabao aur Hindi, English ya apni bhasha mein bolo. Ya neeche likho.',
    listening: 'Sun rahi hoon… bas bolo', thinking: 'Soch rahi hoon…', speaking: 'Bol rahi hoon… rokne ke liye "ruko" bolo', tap: 'Bolne ke liye dabao', stop: 'Ruko',
    cont: 'Wahin se shuru karo', contBtn: 'Lesson jaari rakho', start: 'Pehla lesson shuru karo', startBtn: 'Seekhna shuru karo', due: 'Karne ka kaam',
    none: 'Abhi koi homework nahi', noneHint: 'Practice ya kuch naya seekhne ka achha samay hai.', progress: 'Meri progress', mastered: 'seekh liye', revise: 'dohraane hain', next: 'Agla',
    typeHere: 'Sawaal likho…', send: 'Bhejo', overdue: 'Der ho gayi, phir bhi karo', dueOn: 'Tak', test: 'Test', err: 'Aaj ka plan load nahi hua.', retry: 'Phir koshish karo',
    seeAll: 'Saara homework dekho', openProgress: 'Meri progress kholo' },
}

export default function StudentHome({ student, agent, setPage, refreshKey }) {
  const t = T[student.language === 'en' ? 'en' : 'hi']
  const [today, setToday] = useState(null)
  const [lesson, setLesson] = useState(null)
  const [journey, setJourney] = useState(null)
  const [names, setNames] = useState({})
  const [err, setErr] = useState('')
  const [text, setText] = useState('')
  const [tries, setTries] = useState(0)

  useEffect(() => {
    setErr('')
    const fail = (e) => setErr(e.message)
    api.get(`/api/school/students/${student.id}/today`).then(setToday).catch(fail)
    api.get(`/api/guru/students/${student.id}/state`).then(setLesson).catch(() => setLesson({}))
    api.get(`/api/core/students/${student.id}/journey`).then(setJourney).catch(() => setJourney(null))
    api.get('/api/guru/curriculum').then((c) => setNames(Object.fromEntries(c.concepts.map((x) => [x.id, x.name])))).catch(() => {})
  }, [student.id, refreshKey, tries])

  const h = new Date().getHours()
  const hello = h < 12 ? t.morning : h < 17 ? t.afternoon : t.evening
  const first = (student.name || '').replace(' (demo)', '').split(' ')[0]
  const live = agent?.live
  const st = agent?.state
  const status = !live ? t.tap : st === 'speaking' ? t.speaking : st === 'thinking' ? t.thinking : t.listening
  const concept = lesson?.session?.concept
  const due = (today?.homework || []).filter((a) => a.status === 'not_started' || a.status === 'in_progress')
  const exams = today?.exams || []
  const send = () => { if (text.trim()) { agent.send(text.trim()); setText(''); setPage('guru') } }

  return (
    <div className="page student-home">
      <h1>{hello}, {first}!</h1>

      <section className="ask-card" aria-label={t.ask}>
        <button className={`ask-mic ${live ? 'on' : ''} s-${st || 'idle'}`} onClick={agent?.toggle} aria-pressed={!!live}
          aria-label={live ? t.stop : t.tap}>
          <Icon name="mic" size={34} />
        </button>
        <div className="ask-body">
          <h2>{t.ask}</h2>
          <p className="ask-state" aria-live="polite"><b>{status}</b></p>
          <p className="muted small">{t.askHint}</p>
          <div className="row ask-type">
            <label className="sr-only" htmlFor="ask-text">{t.typeHere}</label>
            <input id="ask-text" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder={t.typeHere} />
            <button onClick={send} disabled={!text.trim()}>{t.send}</button>
          </div>
        </div>
      </section>

      {err && !today && <p className="note bad" role="alert">{t.err} <button className="ghost small" onClick={() => setTries((x) => x + 1)}>{t.retry}</button></p>}

      <div className="home-grid">
        <section className="card continue-card">
          <h3><Icon name="learn" /> {concept ? t.cont : t.start}</h3>
          {concept ? (<>
            <p className="topic">{names[concept] || concept}</p>
            {lesson?.problem?.text && <p className="q">“{lesson.problem.text}”</p>}
            <button onClick={() => setPage('guru')}>{t.contBtn}</button>
          </>) : (<>
            <p className="muted">{today?.items?.find((i) => i.kind === 'learn')?.title || 'Fractions · Percentages · Equations'}</p>
            <button onClick={() => setPage('guru')}>{t.startBtn}</button>
          </>)}
        </section>

        <section className="card">
          <h3><Icon name="book" /> {t.due}</h3>
          {!today && !err && <p className="muted">…</p>}
          {today && due.length === 0 && exams.length === 0 && <EmptyState icon="check" title={t.none}>{t.noneHint}</EmptyState>}
          <ul className="due-list">
            {due.slice(0, 4).map((a) => (
              <li key={a.id}><button className="due-item" onClick={() => setPage('today')}>
                <span><b>{a.title}</b><small>{a.n_items} · {a.class_name}</small></span>
                {a.overdue ? <ProgressChip kind="try">{t.overdue}</ProgressChip> : a.due ? <ProgressChip kind="info">{t.dueOn} {niceDate(a.due)}</ProgressChip> : null}
              </button></li>
            ))}
            {exams.slice(0, 2).map((e) => (
              <li key={`e${e.id}`}><div className="due-item static"><span><b>{e.title}</b><small>{t.test}</small></span><ProgressChip kind="gold">{niceDate(e.day)}</ProgressChip></div></li>
            ))}
          </ul>
          {due.length > 0 && <button className="ghost small" onClick={() => setPage('today')}>{t.seeAll} →</button>}
        </section>

        <section className="card">
          <h3><Icon name="chart" /> {t.progress}</h3>
          {journey ? (<>
            <div className="row wrap">
              <ProgressChip kind="good">{journey.mastered.length} {t.mastered}</ProgressChip>
              {journey.to_revise.length > 0 && <ProgressChip kind="try">{journey.to_revise.length} {t.revise}</ProgressChip>}
            </div>
            {journey.next_goal && <p className="small">{t.next}: <b>{journey.next_goal.name}</b></p>}
            {journey.milestones?.[0] && <p className="small"><ProgressChip kind="gold">{journey.milestones[0].text}</ProgressChip></p>}
            <button className="ghost small" onClick={() => setPage('journey')}>{t.openProgress} →</button>
          </>) : <p className="muted">…</p>}
        </section>
      </div>
    </div>
  )
}
