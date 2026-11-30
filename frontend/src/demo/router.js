// Demo Mode router: answers every /api request in the browser, from bundled fictional data. Nothing reaches a server.
//
//   GET    -> the fixture captured from the real engine (data.json), plus this visitor's demo changes on top
//   writes -> a few are simulated in demo state (enrol students, save attendance, message the teacher, voice turns);
//             every other write is refused with a plain "not available in the demo" message (nothing changes anywhere)
//   unknown GET -> 404 "Not available in the demo", recorded in demoMisses (the smoke test fails on any miss)
//
// installFetchGuard() puts this in front of window.fetch (and WebSocket) while the demo flag is on, so even raw
// fetch() calls (voice metrics, TTS) and sockets never leave the browser. See docs/DEMO_MODE_ARCHITECTURE.md.
import { demoState, isDemo, updateDemoState } from './state.js'
import { createScenario } from './scenarios.js'

let dataPromise = null
let data = null
let scenario = null
export const demoMisses = []
if (typeof window !== 'undefined') window.__pramanaDemo = { misses: demoMisses }      // read by scripts/demo_smoke.py

export function loadDemoData() {
  if (!dataPromise) {
    dataPromise = import('./data.json').then((m) => {
      data = m.default || m
      scenario = createScenario(data.conversations)
      return data
    })
  }
  return dataPromise
}
export const demoData = () => data
export const demoScenario = () => scenario

const REFUSED = 'Not available in the demo. Nothing was changed. Exit the demo to use this for real.'
const clone = (x) => (x == null ? x : JSON.parse(JSON.stringify(x)))
const ok = (json) => ({ status: 200, json })
const fail = (status, detail) => ({ status, json: { detail } })

function pathOf(url) {
  let u
  try { u = new URL(url, 'http://demo.local') } catch { return String(url) }
  u.searchParams.delete('session')
  const q = u.searchParams.toString()
  return u.pathname + (q ? `?${q}` : '')
}

// Query parameters that only mark something as read or repeat the one child in the demo: a fixture without them is the
// same answer. Anything else must match exactly.
const IGNORABLE = ['seen', 'student_id']
function fixtureKey(path) {
  if (data.fixtures[`GET ${path}`] !== undefined) return path
  const [p, q = ''] = path.split('?')
  const params = new URLSearchParams(q)
  IGNORABLE.forEach((k) => params.delete(k))
  const rest = params.toString()
  const alt = p + (rest ? `?${rest}` : '')
  return data.fixtures[`GET ${alt}`] !== undefined ? alt : null
}

function nowLabel() {
  const d = new Date()
  return `${d.getDate()} ${d.toLocaleString('en-IN', { month: 'short' })}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

// ---- demo changes laid over the captured fixtures ----------------------------------------------------------------
function overlay(path, json) {
  const st = demoState()
  const ids = data.ids
  const cls = `/api/school/classes/${ids.class}`
  if (path === cls) {
    const extra = st.enrolled.map((s) => ({ id: s.id, name: s.name, language: 'hinglish', roll_no: s.roll_no }))
    json.students = [...json.students, ...extra]
    if (json.attendance_today?.rows) {
      json.attendance_today.rows = [...json.attendance_today.rows, ...extra.map((s) => ({ ...s, status: null }))]
      if (st.attendance) json.attendance_today.rows = json.attendance_today.rows.map((r) => ({ ...r, status: st.attendance[r.id] || r.status }))
    }
    json.roster_insight = [...(json.roster_insight || []), ...extra.map((s) => ({ ...s, summary: `Not enough evidence about ${s.name} yet.` }))]
    json.assignments = [...st.homework, ...(json.assignments || [])]
  }
  if (path.startsWith('/api/school/classes?') || path === '/api/school/classes') {
    json.forEach((c) => { if (c.id === ids.class) c.n_students = (c.n_students || 0) + st.enrolled.length })
  }
  if (path === `/api/guru/students/${ids.student}/state`) {
    // the Learn screen starts the replay of Asha's first percentages lesson on a fresh page
    json.turns = []
    json.session = null
  }
  const sent = st.messages.map((m, i) => ({ id: 1000 + i, student_id: ids.student, parent_id: ids.parent, teacher_id: ids.teacher,
    direction: 'to_teacher', kind: m.kind || 'information', urgency: 'normal', text: m.text, lang: 'hinglish', created_at: m.at,
    read_at: null, status: 'open', student: 'Asha Verma', parent: 'Meena Verma', teacher: 'Sunita Sharma', when: m.when }))
  if (sent.length) {
    if (path === `/api/family/${ids.parent}/child/${ids.student}/communication`) json.messages = [...sent.reverse(), ...json.messages]
    else if (path === `/api/agent/messages/parent/${ids.parent}` || path === '/api/agent/messages/teacher') return [...sent.reverse(), ...json]
  }
  return json
}

// ---- simulated writes --------------------------------------------------------------------------------------------
function enrol(body) {
  const lines = String(body?.text || '').split(/\n+/).map((l) => l.trim()).filter(Boolean)
  const known = new Set([...Object.keys(data.ids.students), ...demoState().enrolled.map((s) => s.name)].map((n) => n.toLowerCase()))
  let created = 0
  let existing = 0
  updateDemoState((st) => {
    st.enrolled = [...st.enrolled]
    for (const line of lines) {
      const m = line.match(/^\s*(\d+)\s*[,\t]\s*(.+)$/)
      const name = (m ? m[2] : line).split(',')[0].trim()
      if (!name) continue
      if (known.has(name.toLowerCase())) { existing += 1; continue }
      known.add(name.toLowerCase())
      st.enrolled.push({ id: `demo-s${st.enrolled.length + 1}`, name, roll_no: m ? m[1] : String(9 + st.enrolled.length) })
      created += 1
    }
  })
  return ok({ created, existing, parents_linked: 0, demo: true })
}

function voiceSideEffects(role, res) {
  const action = res?.understood?.action
  if (!res?.data?.sent && !(action === 'confirm' && res?.data?.school_changed)) return
  if (role === 'parent' && res.data?.sent) {
    const asked = (data.conversations.parent.turns.find((t) => t.res?.data?.pending)?.res?.data?.pending) || {}
    const text = asked.text || 'Asha shukravaar ko school nahi aa payegi.'
    updateDemoState((st) => { st.messages = [...st.messages, { text, kind: asked.msg_kind, at: Date.now() / 1000, when: nowLabel() }] })
  }
  if (role === 'teacher' && action === 'confirm') {
    updateDemoState((st) => {
      if (st.homework.some((h) => h.id === 'demo-hw1')) return
      st.homework = [{ id: 'demo-hw1', class_id: data.ids.class, title: 'Homework: percentage of a quantity', kind: 'homework', instructions: '',
        due: null, status: 'published', content_id: null, concept_ids: ['m-pct'], created_at: Date.now() / 1000, n_items: 10, submitted: 0 }, ...st.homework]
    })
  }
}

/** Answer one request the way the server would, from demo data. Returns {status, json}. */
export async function demoResponse(method, url, body) {
  await loadDemoData()
  const path = pathOf(url)
  const m = String(method || 'GET').toUpperCase()
  if (m === 'GET') {
    const key = fixtureKey(path)
    if (key) return ok(overlay(key, clone(data.fixtures[`GET ${key}`])))
    demoMisses.push(path)
    return fail(404, 'Not available in the demo.')
  }
  if (path === '/api/auth/session') return ok({ token: 'demo-session', role: body?.role, user_id: body?.user_id, demo: true })
  if (path === '/api/auth/logout' || path === '/api/agent/interrupted' || path === '/api/voice/metrics') return ok({ ok: true })
  if (m === 'PATCH' && path.startsWith('/api/agent/users/')) {
    const [, , , , role] = path.split('/')
    return ok({ ...clone(data.users[role] || {}), ...(body || {}) })
  }
  if (path === '/api/agent/turn') {
    const role = body?.role
    if (!data.conversations[role]) return fail(400, 'Unknown role in the demo.')
    const res = scenario.respond(role, body?.text)
    voiceSideEffects(role, res)
    return ok(clone(res))
  }
  if (path === `/api/guru/students/${data.ids.student}/reset`) { scenario.reset('student'); return ok({ ok: true, demo: true }) }
  if (path === `/api/school/classes/${data.ids.class}/roster`) return enrol(body)
  if (path === `/api/school/classes/${data.ids.class}/attendance`) {
    updateDemoState((st) => { st.attendance = { ...(body?.statuses || {}) } })
    return ok({ ok: true, demo: true })
  }
  if (path === `/api/family/${data.ids.parent}/child/${data.ids.student}/message`) {
    updateDemoState((st) => { st.messages = [...st.messages, { text: String(body?.text || ''), kind: body?.kind, at: Date.now() / 1000, when: nowLabel() }] })
    return ok({ ok: true, demo: true })
  }
  return fail(403, REFUSED)
}

function isApi(url) {
  try {
    const u = new URL(url, window.location.href)
    return u.origin === window.location.origin && u.pathname.startsWith('/api/')
  } catch { return false }
}

async function readBody(init) {
  const b = init?.body
  if (!b) return null
  if (typeof b === 'string') { try { return JSON.parse(b) } catch { return null } }
  if (typeof FormData !== 'undefined' && b instanceof FormData) return Object.fromEntries(b.entries())
  return null
}

/** While the demo flag is on, every same-origin /api request and socket is answered (or refused) in the browser. */
export function installFetchGuard() {
  if (typeof window === 'undefined' || window.__pramanaDemoGuard) return
  window.__pramanaDemoGuard = true
  const realFetch = window.fetch.bind(window)
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input?.url
    if (!isDemo() || !isApi(url)) return realFetch(input, init)
    const method = init.method || (typeof input === 'object' && input?.method) || 'GET'
    const r = await demoResponse(method, url, await readBody(init))
    return new Response(JSON.stringify(r.json), { status: r.status, headers: { 'Content-Type': 'application/json' } })
  }
  const RealWS = window.WebSocket
  if (RealWS) {
    window.WebSocket = function DemoGuardedWebSocket(url, protocols) {
      if (isDemo()) throw new Error('Live connections are not used in the demo.')
      return new RealWS(url, protocols)
    }
    window.WebSocket.prototype = RealWS.prototype
    Object.assign(window.WebSocket, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 })
  }
}
