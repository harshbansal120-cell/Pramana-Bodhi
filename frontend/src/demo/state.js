// Demo Mode: the flag and the demo's own state. See docs/DEMO_MODE_ARCHITECTURE.md.
//
// The flag lives in sessionStorage (this tab only; closing the tab ends the demo). It is a UI switch, NOT a security
// boundary: the server knows nothing about it and its rules are unchanged. In demo mode the browser simply never
// talks to the server (router.js answers every /api request from bundled fictional data).
//
// Demo changes (students enrolled, attendance saved, messages sent) live in their own sessionStorage key, never in the
// real app's keys, and "Reset demo" deletes them.

const FLAG = 'pramana.demo'
const STATE = 'pramana.demo.state'

const ss = () => { try { return window.sessionStorage } catch { return null } }

export function isDemo() { return ss()?.getItem(FLAG) === '1' }

export function enterDemo() {
  ss()?.setItem(FLAG, '1')
  resetDemoState()
}

export function exitDemo() {
  ss()?.removeItem(FLAG)
  ss()?.removeItem(STATE)
  ss()?.removeItem('pramana.demo.tour')
}

const blank = () => ({ enrolled: [], attendance: null, messages: [], homework: [], lessonReset: false, version: 1 })
let state = null

export function demoState() {
  if (!state) {
    try { state = { ...blank(), ...JSON.parse(ss()?.getItem(STATE) || 'null') } } catch { state = blank() }
  }
  return state
}

export function updateDemoState(fn) {
  const next = { ...demoState() }
  fn(next)
  state = next
  try { ss()?.setItem(STATE, JSON.stringify(state)) } catch { /* storage full or blocked: keep it in memory */ }
  return state
}

export function resetDemoState() {
  state = blank()
  try { ss()?.removeItem(STATE) } catch { /* storage */ }
  return state
}
