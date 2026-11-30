import React, { useCallback, useEffect, useState } from 'react'
import { api, setSessionToken, startSession } from './api.js'
import SourceViewer from './SourceViewer.jsx'
import Library from './pages/Library.jsx'
import Tutor from './pages/Tutor.jsx'
import Practice from './pages/Practice.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Evaluation from './pages/Evaluation.jsx'
import Guru from './pages/Guru.jsx'
import Lab from './pages/Lab.jsx'
import Today from './pages/Today.jsx'
import Journey from './pages/Journey.jsx'
import Copilot from './pages/Copilot.jsx'
import Classroom from './pages/Classroom.jsx'
import ClassMode from './pages/ClassMode.jsx'
import Modes, { currentDevice } from './pages/Modes.jsx'
import { offlineRoster } from './offline/store.js'
import Teacher from './pages/Teacher.jsx'
import Parent from './pages/Parent.jsx'
import { PARENT_PAGES, ParentArea } from './pages/ParentPortal.jsx'
import StudentHome from './pages/StudentHome.jsx'
import TeacherHome from './pages/TeacherHome.jsx'
import { Icon } from './components/ui.jsx'
import VoiceHome from './pages/VoiceHome.jsx'
import VoiceStudio from './pages/VoiceStudio.jsx'
import Speaking from './pages/Speaking.jsx'
import VoiceDock from './voice/VoiceDock.jsx'
import { useVoiceAgent } from './voice/useVoiceAgent.js'
import { listenOnce, speakOnce } from './voice/once.js'
import { openLive } from './voice/geminiLive.js'
import { enterDemo, isDemo } from './demo/state.js'
import DemoLayer from './demo/DemoLayer.jsx'
import KeyNotice from './components/KeyNotice.jsx'

// Three kinds of user. For each, the first page is a voice conversation; the dashboards are secondary
// screens that the voice can open. The voice dock is on every page.
// [page id, label, one-line purpose, icon, group]. "main" items are the role's everyday work (bottom tabs on phones);
// "more" items stay one tap away. Every page id is kept, so voice navigation (VIEW_PAGE) and screen actions still work.
export const NAV = {
  student: [['shome', 'Home', 'What to do today', 'home', 'main'], ['guru', 'Learn', 'Lesson with Guru', 'learn', 'main'],
    ['today', 'Homework', 'Homework, material, plan', 'book', 'main'], ['journey', 'My progress', 'What I know, what to revise', 'chart', 'main'],
    ['practice', 'Practice', 'Quizzes and mock exams', 'plan', 'more'], ['dashboard', 'Mastery map', 'All topics at a glance', 'chart', 'more'],
    ['lab', 'Mind Lab', 'How you think and remember', 'insight', 'more'], ['speaking', 'Speaking', 'Pronunciation and expression', 'mic', 'more'],
    ['tutor', 'Doubts', 'Ask about the textbook', 'chat', 'more'], ['modes', 'Modes', 'Shared tablet, offline, phone', 'settings', 'more']],
  teacher: [['thome', 'Home', 'Today in your classes', 'home', 'main'], ['classroom', 'My classes', 'Students, attendance, homework', 'users', 'main'],
    ['teacher', 'Insights', 'Who is struggling and why', 'insight', 'main'], ['copilot', 'Plans & reports', 'Lesson plans, reports, drafts', 'plan', 'main'],
    ['home', 'Assistant', 'Ask about your class', 'chat', 'main'],
    ['voices', 'My voice', 'Your voice and phrases for Guru', 'mic', 'more'], ['classmode', 'Classroom mode', 'One screen for the whole class', 'school', 'more'],
    ['modes', 'Low-resource modes', 'Shared, offline, phone', 'settings', 'more'], ['library', 'Library', 'Sources and ingestion', 'book', 'more'],
    ['evaluation', 'Evaluation', 'Measured results', 'chart', 'more']],
  parent: [['overview', 'Overview', 'How is my child doing?', 'home', 'main'], ['pjourney', 'Learning', 'What they learn, where they struggle', 'learn', 'main'],
    ['homelearn', 'Home learning', 'Activities with things at home', 'heart', 'main'], ['attendance', 'School', 'Attendance, homework, tests', 'school', 'main'],
    ['messages', 'Messages', 'Talk to the teacher', 'message', 'main'],
    ['home', 'Ask Pramāṇa', 'Ask about your child by voice', 'chat', 'more'], ['achievements', 'Achievements', 'Milestones and improvement', 'heart', 'more'],
    ['report', 'Child report', 'The detailed report', 'book', 'more'], ['settings', 'Profile & settings', 'Language, phone line, children', 'settings', 'more']],
}
const ROLE_INFO = {
  student: ['Student', 'Learn maths by talking to Guru', '🎒'],
  teacher: ['Teacher', 'Understand how your class thinks', '🧑‍🏫'],
  parent: ['Parent', "Follow your child's learning", '🏠'],
}
// agent `navigate.view` -> page
export const VIEW_PAGE = {
  student: { home: 'shome', lesson: 'guru', lab: 'lab', today: 'today', modes: 'modes', journey: 'journey', mastery: 'dashboard', practice: 'practice', tutor: 'tutor', speaking: 'speaking' },
  teacher: { home: 'home', classroom: 'classroom', classmode: 'classmode', modes: 'modes', copilot: 'copilot', voices: 'voices', studio: 'teacher', heatmap: 'teacher', misconceptions: 'teacher', practice: 'teacher', student: 'teacher',
    library: 'library', evaluation: 'evaluation' },
  parent: { home: 'home', report: 'report', overview: 'overview', briefing: 'overview', journey: 'pjourney', attendance: 'attendance',
    home_learning: 'homelearn', messages: 'messages', achievements: 'achievements', settings: 'settings', link: 'overview' },
}
export const PAGE_VIEW = { guru: 'lesson', lab: 'lab', today: 'today', classroom: 'classroom', classmode: 'classmode', modes: 'modes', journey: 'journey', copilot: 'copilot', dashboard: 'mastery', practice: 'practice', tutor: 'tutor', home: 'home', teacher: 'studio',
  library: 'library', evaluation: 'evaluation', report: 'report', speaking: 'speaking', voices: 'voices',
  shome: 'home', thome: 'home', overview: 'overview', pjourney: 'journey', attendance: 'attendance', homelearn: 'home_learning', messages: 'messages', achievements: 'achievements', settings: 'settings' }

// Every language Gnani (Prisma STT, Timbre TTS) speaks; Guru replies in it and listens for it
export const LANG_OPTIONS = [['hinglish', 'Hinglish (Hindi + English)'], ['hi', 'हिन्दी Hindi'], ['en', 'English'], ['mr', 'मराठी Marathi'],
  ['bn', 'বাংলা Bengali'], ['ta', 'தமிழ் Tamil'], ['te', 'తెలుగు Telugu'], ['kn', 'ಕನ್ನಡ Kannada'], ['ml', 'മലയാളം Malayalam'],
  ['gu', 'ગુજરાતી Gujarati'], ['pa', 'ਪੰਜਾਬੀ Punjabi'], ['or', 'ଓଡ଼ିଆ Odia']]

function StudentForm({ onDone, onCancel, existing }) {
  const [form, setForm] = useState(existing || { name: '', level: 'beginner', language: 'hinglish', exam_date: '' })
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const [err, setErr] = useState('')
  const save = async () => {
    if (busy) return
    setBusy(true); setErr('')
    const body = { name: form.name, level: form.level, language: form.language, exam_date: form.exam_date || null }
    try {
      const s = existing ? await api.patch(`/api/students/${existing.id}`, body) : await api.post('/api/students', body)
      onDone({ ...s, role: 'student' })
    } catch (e) { setErr(e.message); setBusy(false) }    // was: a failed save left the form stuck on "busy" with no message
  }
  return (
    <div className="modal-backdrop">
      <div className="modal">
        <h2>{existing ? 'Edit profile' : 'New student'}</h2>
        <label>Name<input value={form.name} onChange={set('name')} placeholder="e.g. Asha" autoFocus /></label>
        <label>How well do you know maths?
          <select value={form.level} onChange={set('level')}>
            <option value="beginner">New to it</option>
            <option value="intermediate">Seen it before, rusty</option>
            <option value="advanced">Comfortable, revising for an exam</option>
          </select>
        </label>
        <label>Guru usually speaks
          <select value={form.language} onChange={set('language')}>
            {LANG_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label>Exam date (optional)<input type="date" value={form.exam_date || ''} onChange={set('exam_date')} /></label>
        <div className="row end">
          {onCancel && <button className="ghost" onClick={onCancel}>Cancel</button>}
          <button disabled={!form.name.trim() || busy} onClick={save}>{existing ? 'Save' : 'Start'}</button>
          {err && <span className="note bad small" role="alert">{err}</span>}
        </div>
      </div>
    </div>
  )
}

function AdultForm({ role, existing, onDone, onCancel }) {
  const [name, setName] = useState(existing?.name || '')
  const [language, setLanguage] = useState(existing?.language || 'hinglish')
  const [children, setChildren] = useState((existing?.children || []).map((c) => c.id))
  const [students, setStudents] = useState([])
  useEffect(() => { if (role === 'parent') api.get('/api/students').then(setStudents) }, [role])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const save = async () => {
    if (busy) return
    setBusy(true); setErr('')
    try {
      const u = existing
        ? await api.patch(`/api/agent/users/${role}/${existing.id}`, { name, language, children })
        : await api.post('/api/agent/users', { name, role, language, children })
      onDone(u)
    } catch (e) { setErr(e.message); setBusy(false) }
  }
  return (
    <div className="modal-backdrop">
      <div className="modal">
        <h2>{existing ? 'Edit profile' : `New ${role}`}</h2>
        <label>Name<input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>
        <label>Reply to me in
          <select value={language} onChange={(e) => setLanguage(e.target.value)}>
            {LANG_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        {role === 'parent' && (
          <div>
            <small className="muted">Your child (you will only hear about the children you link)</small>
            {students.length === 0 && <p className="muted small">No student profiles yet. Ask your child to create one first.</p>}
            <div className="row wrap">{students.map((s) => (
              <label key={s.id} className="check-row"><input type="checkbox" checked={children.includes(s.id)}
                onChange={(e) => setChildren(e.target.checked ? [...children, s.id] : children.filter((x) => x !== s.id))} /> {s.name}</label>
            ))}</div>
          </div>
        )}
        <div className="row end">
          {onCancel && <button className="ghost" onClick={onCancel}>Cancel</button>}
          <button disabled={!name.trim() || busy} onClick={save}>{existing ? 'Save' : 'Continue'}</button>
        </div>
        {err && <p className="note bad small" role="alert">{err}</p>}
        <div className="row end">
        </div>
      </div>
    </div>
  )
}

// Languages the sign-in can start in (it then follows whatever language the person actually speaks)
const SIGNIN_LANGS = [['hinglish', 'Hinglish'], ['hi', 'हिन्दी'], ['en', 'English'], ['mr', 'मराठी'], ['bn', 'বাংলা'], ['ta', 'தமிழ்'],
  ['te', 'తెలుగు'], ['kn', 'ಕನ್ನಡ'], ['ml', 'മലയാളം'], ['gu', 'ગુજરાતી'], ['pa', 'ਪੰਜਾਬੀ'], ['or', 'ଓଡ଼ିଆ']]
const SIGNIN_BCP = { en: 'en-IN', hinglish: 'hi-IN', hi: 'hi-IN', mr: 'mr-IN', bn: 'bn-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', gu: 'gu-IN', pa: 'pa-IN', or: 'or-IN' }
function defaultSigninLang() {
  try { const saved = localStorage.getItem('pramana.signinLang'); if (saved) return saved } catch { /* storage */ }
  const nav = (navigator.language || '').toLowerCase()
  const code = nav.split('-')[0]
  if (code === 'en') return nav.endsWith('-in') ? 'hinglish' : 'en'
  return SIGNIN_BCP[code] ? code : 'hinglish'
}

// Sign in by speaking: "Main Sunita, teacher hoon". Asks only for what is missing and waits for a spoken yes.
// Works in every Indian language Gnani / Gemini Live handle: the reply follows the language the person speaks.
function VoiceSignIn({ onPick }) {
  const [lang, setLangState] = useState(defaultSigninLang)
  const setLang = (l) => { setLangState(l); try { localStorage.setItem('pramana.signinLang', l) } catch { /* storage */ } }
  const [status, setStatus] = useState(null)
  const [busy, setBusy] = useState(false)
  const [lines, setLines] = useState([])
  const [err, setErr] = useState('')
  useEffect(() => { api.get('/api/agent/status').then(setStatus).catch(() => setStatus({})) }, [])
  const gnani = !!(status?.gnani?.ready || status?.gnani?.configured)
  // Gemini Live: Gemini streams the conversation; every turn still goes through /api/agent/identify.
  const runLive = async () => {
    let state = null
    let sess = null
    let finished = false
    const first = await api.post('/api/agent/identify', { text: '', state, lang })
    state = first.state
    setLines((l) => [...l, { who: 'agent', text: first.say }])
    await new Promise((resolve, reject) => {
      openLive({
        purpose: 'signin',
        onUtterance: async (text) => {
          if (finished || !text) return ''
          setLines((l) => [...l, { who: 'user', text }])
          const res = await api.post('/api/agent/identify', { text, state, lang })
          state = res.state
          setLines((l) => [...l, { who: 'agent', text: res.say }])
          if (res.done) {
            finished = true
            try { sessionStorage.setItem('pramana.autolive', '1') } catch { /* storage */ }
            // let Guru finish "Welcome, Asha!" before the page changes
            setTimeout(() => { sess?.close(); onPick(res.done.role, res.done.user); resolve() }, 1800)
          }
          return res.speak || res.say
        },
        onClose: () => { if (!finished) resolve() },
      }).then((s) => { sess = s; s.say(first.speak || first.say) }).catch(reject)
      setTimeout(() => { if (!finished) { sess?.close(); resolve() } }, 120000)
    })
  }
  const run = async () => {
    setBusy(true); setErr('')
    if (status?.voice === 'live') {
      try { await runLive(); setBusy(false); return } catch (e) { setErr(`Gemini Live unavailable, using ${gnani ? 'Gnani' : 'browser'} voice.`) }
    }
    // Gnani is primary; if it fails during sign-in, Gemini Live (the fallback) carries the conversation
    const viaLiveFallback = async (e) => {
      if (!status?.live?.available) return false
      setErr(`Gnani unavailable (${String(e?.message || e).slice(0, 60)}); using Gemini Live.`)
      try { await runLive(); return true } catch { return false }
    }
    let state = null
    try {
      let res = await api.post('/api/agent/identify', { text: '', state, lang })
      for (let turn = 0; turn < 8; turn++) {
        setLines((l) => [...l, { who: 'agent', text: res.say }])
        await speakOnce(res, gnani)
        if (res.done) {
          try { sessionStorage.setItem('pramana.autolive', '1') } catch { /* storage */ }
          onPick(res.done.role, res.done.user)
          return
        }
        state = res.state
        // listen in the language of the conversation so far (it switches as soon as the person speaks another one)
        const heard = await listenOnce(gnani, { lang: SIGNIN_BCP[res.lang] || SIGNIN_BCP[lang] || 'auto' })
        if (heard.text) setLines((l) => [...l, { who: 'user', text: heard.text }])
        res = await api.post('/api/agent/identify', { text: heard.text || '', state, lang: res.lang || lang })
      }
    } catch (e) { if (!(gnani && await viaLiveFallback(e))) setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="voice-signin">
      <button className={`orb big ${busy ? 'on' : ''}`} onClick={busy ? undefined : run} aria-label="Sign in by speaking">🎙</button>
      <div>
        <b>Tap once and say who you are</b>
        <p className="muted small">For example: “Main Sunita, teacher hoon”, “I am Ravi, a student”, “நான் ரவி, மாணவன்” or “Main Asha ki mummy hoon”. Speak in any Indian language.</p>
        <div className="row wrap signin-langs" role="radiogroup" aria-label="Language">
          {SIGNIN_LANGS.map(([code, label]) => (
            <button key={code} className={`chip ${lang === code ? 'on' : ''}`} aria-pressed={lang === code} disabled={busy} onClick={() => setLang(code)}>{label}</button>
          ))}
        </div>
        {lines.slice(-4).map((l, i) => <p key={i} className={`small signin-${l.who}`}>{l.who === 'user' ? '🗣 ' : ''}{l.text}</p>)}
        {err && <p className="note bad small">{err}</p>}
      </div>
    </div>
  )
}

// Shared Device Mode: the tablet belongs to a class; students tap their name or just say it.
function DeviceSignIn({ onPick }) {
  const dev = currentDevice()
  const [info, setInfo] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (dev) api.get(`/api/school/devices/${dev.id}`).then(setInfo).catch(() => setInfo(null)) }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!dev || !info) return null
  const choose = async (body) => {
    try {
      const u = await api.post(`/api/school/devices/${dev.id}/switch`, body)
      try { sessionStorage.setItem('pramana.autolive', '1') } catch { /* storage */ }
      onPick('student', u)
    } catch (e) { setErr(e.status === 404 ? "I didn't catch a name from this class. Try again or tap your name." : e.message) }
  }
  const listen = async () => {
    setBusy(true); setErr('')
    const l = defaultSigninLang()
    await speakOnce({ say: 'Apna naam boliye. Say your name.', speak_deva: 'अपना नाम बोलिए। Say your name.', lang: 'hinglish' }, false)
    const heard = await listenOnce(false, { lang: SIGNIN_BCP[l] || 'hi-IN' }).catch(() => ({ text: '' }))
    setBusy(false)
    if (heard.text) choose({ text: heard.text })
  }
  return (
    <div className="device-signin card">
      <b>{info.class_name || 'Shared tablet'}: who is learning now?</b>
      <div className="row wrap">{info.roster.map((s) => <button key={s.id} className="ghost" onClick={() => choose({ student_id: s.id })}>{s.name}</button>)}</div>
      <button className={`orb ${busy ? 'on' : ''}`} onClick={listen} aria-label="Say your name">🎙</button>
      <small className="muted">Tap the mic and say “Main Diya hoon”. Each student's progress is saved separately.</small>
      {err && <p className="note bad small">{err}</p>}
    </div>
  )
}

// Demo Mode entry: an interactive tour of the real screens with a fictional school; no account, server or keys needed
function DemoEntry({ onStart }) {
  return (
    <div className="demo-entry">
      <b>Explore the interactive demo</b>
      <p className="small">A guided tour with a fictional school: hear a student, a teacher and a parent use Pramāṇa Bodhi by voice. Nothing
        is saved or sent, and no sign-in is needed.</p>
      <div className="row">
        <button onClick={() => onStart('all')}>Start the full tour</button>
        <button className="ghost" onClick={() => onStart('student')}>Student</button>
        <button className="ghost" onClick={() => onStart('teacher')}>Teacher</button>
        <button className="ghost" onClick={() => onStart('parent')}>Parent</button>
      </div>
    </div>
  )
}

function Welcome({ onPick, onDemo, status }) {
  const [role, setRole] = useState(null)
  const [list, setList] = useState([])
  const [creating, setCreating] = useState(false)
  useEffect(() => { if (role) api.get(`/api/agent/users?role=${role}`).then(setList).catch(() => setList([])) }, [role])
  return (
    <div className="welcome">
      <div className="brand-logo"><img src="/logo.png" alt="Pramāṇa Bodhi: Understanding. Awakening. Growth." /></div>
      {!role ? (
        <>
          {onDemo && <DemoEntry onStart={onDemo} />}
          <KeyNotice status={status} where="welcome" />
          <DeviceSignIn onPick={onPick} />
          <VoiceSignIn onPick={onPick} />
          <h2>…or tap who you are</h2>
          <div className="role-cards">
            {Object.entries(ROLE_INFO).map(([r, [label, hint, icon]]) => (
              <button key={r} className="role-card" onClick={() => setRole(r)}><span>{icon}</span><b>{label}</b><small>{hint}</small></button>
            ))}
          </div>
          <p className="muted small">Everything works by voice, in English, Hindi, Hinglish and every major Indian language. The screens are there when you want them.</p>
        </>
      ) : (
        <>
          <h2>{ROLE_INFO[role][0]}: who are you?</h2>
          <div className="profile-list">
            {list.map((u) => <button key={u.id} className="ghost" onClick={() => onPick(role, u)}>{u.name}</button>)}
            <button onClick={() => setCreating(true)}>+ New {ROLE_INFO[role][0].toLowerCase()}</button>
          </div>
          <button className="ghost small" onClick={() => setRole(null)}>← Back</button>
        </>
      )}
      {creating && role === 'student' && <StudentForm onDone={(u) => onPick(role, u)} onCancel={() => setCreating(false)} />}
      {creating && role !== 'student' && <AdultForm role={role} onDone={(u) => onPick(role, u)} onCancel={() => setCreating(false)} />}
    </div>
  )
}

export default function App() {
  const [session, setSession] = useState(null)        // {role, user}
  const [page, setPage] = useState(null)
  const [status, setStatus] = useState(null)
  const [viewer, setViewer] = useState(null)
  const [editing, setEditing] = useState(false)
  const [moreOpen, setMoreOpen] = useState(null)        // phones: the "More" sheet or the profile sheet
  const [practiceIntent, setPracticeIntent] = useState(null)
  const [focus, setFocus] = useState(null)            // voice-driven focus for secondary screens
  const [childId, setChildId] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [labFocus, setLabFocus] = useState(null)       // e.g. an experiment Guru offered during the lesson
  const [modesIntent, setModesIntent] = useState(null) // a mode command said on another screen, run on the Modes page
  const role = session?.role
  const user = session?.user
  const [demo, setDemo] = useState(isDemo)             // Demo Mode (demo/): the browser answers every request itself
  useEffect(() => { document.body.classList.toggle('demo-on', demo) }, [demo])
  const startDemo = (section) => {
    try { sessionStorage.setItem('pramana.demo.tour', section) } catch { /* storage */ }
    enterDemo()
    setDemo(true)
  }

  const refreshStatus = useCallback(() => api.get('/api/status').then(setStatus).catch(() => setStatus(null)), [])
  useEffect(() => {
    refreshStatus()
    if (isDemo()) return                                  // the demo signs in its own fictional users
    let saved = null
    try { saved = JSON.parse(localStorage.getItem('pramana.session') || 'null') } catch { /* storage unavailable */ }
    if (saved?.role && saved?.id) {
      api.get(`/api/agent/users?role=${saved.role}`).then((list) => {
        const u = list.find((x) => x.id === saved.id)
        if (u) pick(saved.role, u)
      }).catch(() => {})
    }
  }, [refreshStatus])  // eslint-disable-line react-hooks/exhaustive-deps

  async function pick(r, u) {
    // a session first, so every request from now on acts as this user only (and nothing else they could not do)
    try { await startSession(r, u.id) } catch (e) { console.warn('could not start a session', e) }
    setSession({ role: r, user: u })
    setPage(NAV[r][0][0])
    setChildId(r === 'parent' ? u.children?.[0]?.id || null : null)
    if (!isDemo()) { try { localStorage.setItem('pramana.session', JSON.stringify({ role: r, id: u.id })) } catch { /* storage unavailable */ } }
  }

  const onNavigate = useCallback((nav, res) => {
    const target = VIEW_PAGE[role]?.[nav.view]
    if (nav.view === 'practice' && nav.mode) setPracticeIntent({ mode: nav.mode, autostart: !!nav.autostart, n: Date.now() })   // "mock exam dena hai"
    if (target) setPage(target)
    if (nav.child) setChildId(nav.child)
    setFocus({ ...nav, data: res?.data, n: Date.now() })
  }, [role])
  const onData = useCallback((data) => {
    if (data?.voices_changed || data?.sent || data?.messages || data?.school_changed || data?.linked) setRefreshKey((k) => k + 1)
    if (data?.demo_job) {
      const poll = async () => {
        const j = await api.get(`/api/guru/teacher/jobs/${data.demo_job}`)
        if (j.status === 'done') setRefreshKey((k) => k + 1); else setTimeout(poll, 1500)
      }
      poll()
    }
  }, [])

  const agent = useVoiceAgent({ role, user, view: PAGE_VIEW[page], childId, onNavigate, onData })
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false)
    window.addEventListener('online', on); window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  // every screen is reachable by voice: these actions are sent to the brain with each turn
  useEffect(() => {
    if (!role) return undefined
    const nav = NAV[role].map(([id, label, hint]) => ({ id: `go_${id}`, label: `Open ${label}`, keywords: [...label.toLowerCase().split(' '), ...hint.toLowerCase().split(/[ ,]+/)], run: () => setPage(id) }))
    // the four low-resource modes, from any screen
    const mode = (id) => (args) => { setPage('modes'); setTimeout(() => setModesIntent({ id, args, n: Date.now() }), 60) }
    const modes = [
      { id: 'classroom_mode', label: 'Start classroom mode on this screen for the whole class', keywords: ['classroom', 'mode', 'projector', 'whole', 'class'], run: () => setPage('classmode') },
      { id: 'shared_device_on', label: 'Set up this tablet as a shared device for a class', keywords: ['shared', 'tablet', 'device', 'setup'], run: mode('shared_device_on') },
      { id: 'group_practice', label: 'Start group practice: students take turns on this tablet', keywords: ['group', 'practice', 'turns', 'together', 'toli'], run: mode('group_practice') },
      { id: 'group_test', label: 'Give each student a short test in turn', keywords: ['test', 'each', 'student', 'assessment', 'turn'], run: mode('group_test') },
      { id: 'join_class', label: "Join the teacher's class session with a code", keywords: ['join', 'session', 'code', 'class'], run: mode('join_class') },
      { id: 'offline_download', label: 'Download lessons for offline use', keywords: ['download', 'offline', 'lessons', 'internet'], run: mode('offline_download') },
      { id: 'offline_practice', label: 'Practise offline on a topic', keywords: ['offline', 'practice', 'practise'], run: mode('offline_practice') },
      { id: 'offline_quiz', label: 'Take an offline quiz', keywords: ['offline', 'quiz', 'test'], run: mode('offline_quiz') },
      { id: 'offline_sync', label: 'Sync offline answers now', keywords: ['sync', 'offline', 'answers', 'upload'], run: mode('offline_sync') },
      { id: 'phone_call', label: 'Try basic phone mode (a simulated phone call)', keywords: ['phone', 'call', 'ivr', 'basic', 'mobile'], run: mode('phone_call') },
    ]
    const extra = [
      ...modes,
      { id: 'sign_out', label: 'Sign out or switch user', keywords: ['sign', 'out', 'logout', 'switch', 'user'], run: () => document.querySelector('.student-box .ghost:last-child')?.click() },
      { id: 'voice_off', label: 'Stop speaking aloud (mute Guru)', keywords: ['mute', 'quiet', 'chup', 'stop', 'speaking'], run: () => agent.setVoiceOut(false) },
      { id: 'voice_on', label: 'Speak aloud again (unmute Guru)', keywords: ['unmute', 'speak', 'aloud', 'bolo'], run: () => agent.setVoiceOut(true) },
    ]
    return agent.registerActions([...nav, ...extra])
  }, [role, agent.registerActions])  // eslint-disable-line react-hooks/exhaustive-deps
  // Shared Device Mode: "Main Diya hoon" / "ab Kabir ki baari" / "next student" switches the student instantly
  useEffect(() => {
    const dev = currentDevice()
    if (!dev || role !== 'student') return undefined
    const re = /(main|mai|i am|i'm|this is)\s+\w+\s*(hoon|hun|here)?$|\w+\s+(ki|ka|ke)\s+(baari|turn)|^(switch to|now it'?s)\s+\w+|next student|agla (student|bachcha)|\w+'?s turn/i
    return agent.registerGlobalHandler((text) => {
      if (!re.test(text.trim())) return null
      if (!navigator.onLine) {                     // offline: switch using the roster in the downloaded pack
        const words = text.toLowerCase().split(/\s+/)
        const st = offlineRoster().find((r) => words.includes(r.name.toLowerCase().split(' ')[0]))
        if (!st) return Promise.resolve({ say: "I couldn't find that name in the downloaded class list." })
        setTimeout(() => pick('student', { ...st, role: 'student', language: st.language || 'hinglish' }), 900)
        return Promise.resolve({ say: `Okay, ${st.name}'s turn.` })
      }
      return api.post(`/api/school/devices/${dev.id}/switch`, { text }).then((u) => {
        try { sessionStorage.setItem('pramana.autolive', '1') } catch { /* storage */ }
        setTimeout(() => pick('student', u), 900)
        return { say: u.name === user?.name ? `You are ${u.name}.` : `Okay, ${u.name}'s turn.` }
      }).catch(() => null)
    })
  }, [role, user?.id])  // eslint-disable-line react-hooks/exhaustive-deps

  const demoLayer = demo && <DemoLayer role={role} page={page} pick={pick} setPage={setPage} agent={agent} />
  if (!session) return <>{demo ? <div className="welcome"><div className="brand-logo"><img src="/logo.png" alt="Pramāṇa Bodhi" /></div><p className="muted">Opening the demo… If the tour is closed, use “Resume tour” above to continue, or “Exit demo” to sign in for real.</p></div> : <Welcome onPick={pick} onDemo={startDemo} status={status} />}{demoLayer}</>

  const signOut = () => {
    agent.stop()
    setSession(null)
    api.post('/api/auth/logout').catch(() => {}).finally(() => setSessionToken(null))
    try { localStorage.removeItem('pramana.session') } catch { /* storage unavailable */ }
  }
  const openSource = (unit, quote) => setViewer({ unit, quote })
  const startPractice = (intent) => { setPracticeIntent(intent); setPage('practice') }
  const student = role === 'student' ? user : null
  const openLab = (focus) => { setLabFocus(focus); setPage('lab') }
  const ctx = { student, status, openSource, startPractice, refreshStatus, setPage, openLab }

  return (
    <div className={`shell ${viewer ? 'with-viewer' : ''}`}>
      <header className="topbar">
        <img src="/logo-mark.png" alt="" />
        <b>Pramāṇa Bodhi</b>
        <span className="who" title={user.name}>{user.name}</span>
        <button className="small" onClick={() => setMoreOpen('profile')} aria-label="Profile and switch user">☰</button>
      </header>
      <nav className="sidebar" aria-label="Main">
        <div className="brand">
          <img className="brand-mark brand-emblem" src="/logo-mark.png" alt="" />
          <div><b>Pramāṇa Bodhi</b><small>Understanding. Awakening. Growth.</small></div>
        </div>
        {NAV[role].filter((n) => n[4] === 'main').map(([id, label, hint, icon]) => (
          <button key={id} className={`nav ${page === id ? 'active' : ''}`} aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
            <span><span className="nav-ic"><Icon name={icon} size={18} /></span>{label}</span><small>{hint}</small>
          </button>
        ))}
        <details className="nav-more" open={NAV[role].some((n) => n[4] === 'more' && n[0] === page) || undefined}>
          <summary>More</summary>
          {NAV[role].filter((n) => n[4] === 'more').map(([id, label, hint, icon]) => (
            <button key={id} className={`nav ${page === id ? 'active' : ''}`} aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
              <span><span className="nav-ic"><Icon name={icon} size={18} /></span>{label}</span><small>{hint}</small>
            </button>
          ))}
        </details>
        <div className="spacer" />
        <div className="student-box">
          <small>{ROLE_INFO[role][0]}</small>
          <b>{user.name}</b>
          <div className="row">
            <button className="ghost small" onClick={() => setEditing(true)}>Edit profile</button>
            <button className="ghost small" onClick={signOut}>Switch user</button>
          </div>
        </div>
      </nav>

      <main className={`main on-${page}`}>
        <KeyNotice status={status} />
        {!online && <div className="offline-banner">Offline: downloaded lessons and practice still work (Modes → Offline). Answers sync when the internet returns.</div>}
        <div className="main-scroll">
          {page === 'shome' && student && <StudentHome student={student} agent={agent} setPage={setPage} refreshKey={refreshKey} />}
          {page === 'thome' && role === 'teacher' && <TeacherHome user={user} agent={agent} setPage={setPage} setFocus={setFocus} refreshKey={refreshKey} />}
          {page === 'guru' && <Guru {...ctx} agent={agent} />}
          {page === 'lab' && <Lab {...ctx} labFocus={labFocus} clearLabFocus={() => setLabFocus(null)} />}
          {page === 'today' && <Today {...ctx} agent={agent} refreshKey={refreshKey} focus={focus} />}
          {page === 'journey' && <Journey student={student} agent={agent} refreshKey={refreshKey} focus={focus} />}
          {page === 'copilot' && <Copilot user={user} agent={agent} focus={focus} refreshKey={refreshKey} />}
          {page === 'classroom' && <Classroom user={user} refreshKey={refreshKey} agent={agent} focus={focus} />}
          {page === 'classmode' && <ClassMode owner={role === 'teacher' ? user.id : `device:${currentDevice()?.id || user.id}`} agent={agent} focus={focus}
            lang={user.language === 'en' ? 'en' : 'hinglish'} title={role === 'teacher' ? 'Classroom mode' : 'Group practice'} />}
          {page === 'modes' && <Modes role={role} user={user} agent={agent} setPage={setPage} student={student} intent={modesIntent}
            onSwitchStudent={(u) => { try { sessionStorage.setItem('pramana.autolive', '1') } catch { /* storage */ } pick('student', u) }} />}
          {page === 'dashboard' && <Dashboard {...ctx} />}
          {page === 'speaking' && <Speaking {...ctx} agent={agent} />}
          {page === 'voices' && <VoiceStudio user={user} agent={agent} refreshKey={refreshKey} />}
          {page === 'practice' && <Practice {...ctx} intent={practiceIntent} clearIntent={() => setPracticeIntent(null)} />}
          {page === 'tutor' && <Tutor {...ctx} />}
          {page === 'home' && <VoiceHome role={role} user={user} agent={agent} childId={childId} setChildId={setChildId} refreshKey={refreshKey} />}
          {page === 'teacher' && <Teacher {...ctx} agent={agent} focus={focus} refreshKey={refreshKey} />}
          {page === 'library' && <Library {...ctx} />}
          {page === 'evaluation' && <Evaluation />}
          {page === 'report' && <Parent user={user} childId={childId} setChildId={setChildId} />}
          {role === 'parent' && PARENT_PAGES.includes(page) && <ParentArea page={page} user={user} childId={childId} setChildId={setChildId} agent={agent}
            setPage={setPage} refreshKey={refreshKey} onEditProfile={() => setEditing(true)} />}
        </div>
        <VoiceDock agent={agent} role={role} compact={['lab', 'classroom', 'modes', 'journey', 'copilot'].includes(page) || !['guru', 'today', 'home', 'speaking', 'voices'].includes(page)}
          placeholder={role === 'student' ? "…or type, e.g. 'I think 3/9 because 1 plus 2 is 3'" : role === 'teacher'
            ? '…or type, e.g. "kaun se bachche percentage mein kamzor hain?"' : '…or type, e.g. "How is my child doing?"'} />
      </main>

      <nav className="bottomnav" aria-label="Main">
        {NAV[role].filter((n) => n[4] === 'main').slice(0, 4).map(([id, label, , icon]) => (
          <button key={id} className={page === id ? 'active' : ''} aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
            <Icon name={icon} size={22} />{label}
          </button>
        ))}
        <button className={NAV[role].slice(4).some((n) => n[0] === page) && NAV[role].findIndex((n) => n[0] === page) >= 4 ? 'active' : ''}
          onClick={() => setMoreOpen('more')}><Icon name="more" size={22} />More</button>
      </nav>
      {moreOpen && (
        <div className="more-sheet" onClick={() => setMoreOpen(null)} onKeyDown={(e) => e.key === 'Escape' && setMoreOpen(null)}>
          <div className="sheet" role="dialog" aria-modal="true" aria-label={moreOpen === 'profile' ? 'Profile' : 'More pages'} onClick={(e) => e.stopPropagation()}>
            {moreOpen === 'more' && NAV[role].filter((n, i) => i >= 4 && !(n[4] === 'main' && i < 4)).map(([id, label, hint, icon]) => (
              <button key={id} className="item" onClick={() => { setPage(id); setMoreOpen(null) }} autoFocus={false}>
                <Icon name={icon} /><span>{label}<small>{hint}</small></span>
              </button>
            ))}
            {moreOpen === 'profile' && (<>
              <p className="small muted">{ROLE_INFO[role][0]}</p><h3>{user.name}</h3>
              <div className="sheet-opts">
                <label><input type="checkbox" checked={agent.voiceOut} onChange={(e) => agent.setVoiceOut(e.target.checked)} /> Speak replies aloud</label>
                <label>Language I speak
                  <select value={agent.speechLang} onChange={(e) => agent.setSpeechLang(e.target.value)}>
                    {LANG_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select></label>
              </div>
              <button className="item" onClick={() => { setEditing(true); setMoreOpen(null) }}><Icon name="settings" /><span>Edit profile and language</span></button>
              <button className="item" onClick={() => { setMoreOpen(null); signOut() }}><Icon name="users" /><span>Switch user<small>The next person signs in; this session ends.</small></span></button>
            </>)}
            <button className="ghost" style={{ marginTop: 12, width: '100%' }} onClick={() => setMoreOpen(null)}>Close</button>
          </div>
        </div>
      )}
      {viewer && <SourceViewer {...viewer} openSource={openSource} onClose={() => setViewer(null)} />}
      {editing && role === 'student' && <StudentForm existing={user} onDone={(u) => { pick('student', u); setEditing(false) }} onCancel={() => setEditing(false)} />}
      {editing && role !== 'student' && <AdultForm role={role} existing={user} onDone={(u) => { pick(role, u); setEditing(false) }} onCancel={() => setEditing(false)} />}
      {demoLayer}
    </div>
  )
}
