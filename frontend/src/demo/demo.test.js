// Demo Mode tests: audio controller, tour engine, scenario engine, router (no server), isolation, and consistency
// between the data, the recorded audio and the tour. The full click-through runs in scripts/demo_smoke.py.
import fs from 'node:fs'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import data from './data.json'
import manifest from './audio.json'
import { createAudioController } from './audio.js'
import { createScenario, normalize } from './scenarios.js'
import { createTour } from './tourEngine.js'
import { STEPS, stepsFor } from './tours.js'
import { demoMisses, demoResponse, installFetchGuard, loadDemoData } from './router.js'
import { demoState, enterDemo, exitDemo, isDemo, resetDemoState } from './state.js'
import { NAV } from '../App.jsx'

const ids = data.ids
const flush = () => new Promise((r) => setTimeout(r, 0))

// a stand-in for HTMLAudioElement: play() resolves (or rejects like a blocked autoplay); end() fires `ended`
function fakeAudio({ block = false } = {}) {
  const made = []
  const create = (src) => {
    const a = { src, paused: true, currentTime: 0, duration: 2, blocked: block,
      play() { if (a.blocked) { a.blocked = false; return Promise.reject(Object.assign(new Error('blocked'), { name: 'NotAllowedError' })) } a.paused = false; return Promise.resolve() },
      pause() { a.paused = true },
      end() { a.onended && a.onended() } }
    made.push(a)
    return a
  }
  return { create, made }
}

describe('audio controller (one clip at a time)', () => {
  it('plays a clip and resolves when it ends', async () => {
    const fa = fakeAudio()
    const ctl = createAudioController({ createAudio: fa.create })
    const p = ctl.play('n-intro')
    await flush()
    expect(ctl.state).toBe('playing')
    expect(fa.made[0].src).toBe(manifest['n-intro'].src)
    fa.made[0].end()
    expect(await p).toBe('ended')
    expect(ctl.state).toBe('idle')
  })
  it('a new clip stops the previous one, and a late "ended" from the old clip is ignored', async () => {
    const fa = fakeAudio()
    const ctl = createAudioController({ createAudio: fa.create })
    const first = ctl.play('s-u0')
    const second = ctl.play('s-a0')
    expect(await first).toBe('stopped')
    expect(fa.made[0].paused).toBe(true)
    fa.made[0].end()                                     // stale callback
    await flush()
    expect(ctl.state).toBe('playing')
    fa.made[1].end()
    expect(await second).toBe('ended')
  })
  it('a blocked autoplay waits for a click (retry) instead of skipping', async () => {
    const fa = fakeAudio({ block: true })
    const ctl = createAudioController({ createAudio: fa.create })
    const p = ctl.play('n-intro')
    await flush(); await flush()
    expect(ctl.state).toBe('blocked')
    ctl.retry()
    await flush()
    expect(ctl.state).toBe('playing')
    fa.made[0].end()
    expect(await p).toBe('ended')
  })
  it('missing clips resolve at once; muted clips resolve without audio', async () => {
    const fa = fakeAudio()
    const ctl = createAudioController({ createAudio: fa.create, silentMs: 1 })
    expect(await ctl.play('no-such-clip')).toBe('missing')
    ctl.setMuted(true)
    expect(await ctl.play('n-intro')).toBe('muted')
    expect(fa.made.length).toBe(0)
  })
  it('pause and resume keep the same clip', async () => {
    const fa = fakeAudio()
    const ctl = createAudioController({ createAudio: fa.create })
    const p = ctl.play('n-intro')
    await flush()
    ctl.pause()
    expect(ctl.state).toBe('paused')
    ctl.resume()
    await flush()
    expect(ctl.state).toBe('playing')
    fa.made[0].end()
    expect(await p).toBe('ended')
  })
})

describe('scenario engine (deterministic)', () => {
  it('answers the scripted lines in order with their clip ids', () => {
    const sc = createScenario(data.conversations)
    const first = sc.next('student')
    expect(first.clip).toBe('s-u0')
    const r = sc.respond('student', first.text)
    expect(r.say).toBe(data.conversations.student.turns[0].res.say)
    expect(r.demo_audio).toBe('s-a0')
    expect(sc.next('student').index).toBe(1)
  })
  it('the same words always give the same reply (two runs are identical)', () => {
    const run = () => { const sc = createScenario(data.conversations); return data.conversations.teacher.turns.map((t) => sc.respond('teacher', t.user).say) }
    expect(run()).toEqual(run())
  })
  it('anything off-script gets an honest hint, never an invented answer', () => {
    const sc = createScenario(data.conversations)
    const r = sc.respond('parent', 'What is the capital of France?')
    expect(r.demo_hint).toBe(true)
    expect(r.say).toContain(data.conversations.parent.turns[0].user)
    expect(sc.position('parent')).toBe(0)
  })
  it('typing a later line skips ahead; seek and reset rewind', () => {
    const sc = createScenario(data.conversations)
    sc.respond('student', data.conversations.student.turns[2].user.toUpperCase() + '!')
    expect(sc.position('student')).toBe(3)
    sc.seek('student', 1)
    expect(sc.next('student').index).toBe(1)
    sc.reset()
    expect(sc.position('student')).toBe(0)
  })
  it('normalises case, accents and punctuation only', () => {
    expect(normalize('  Haan! ')).toBe('haan')
    expect(normalize('Pramāṇa')).toBe('pramana')
  })
})

function tourDeps(over = {}) {
  const log = []
  return { log, deps: {
    prepare: async (s) => { log.push(`prepare:${s.id}`) },
    findTarget: async (sel) => (sel === '#missing' ? null : {}),
    run: async (s) => { log.push(`run:${s.id}`) },
    stopAudio: () => log.push('stop'), pauseAudio: () => log.push('pause'), resumeAudio: () => log.push('resume'),
    reset: () => log.push('reset'),
    ...over,
  } }
}
const STEPS3 = [{ id: 'a', target: '#a', action: 'narrate' }, { id: 'b', target: '#missing' }, { id: 'c', summary: true }]

describe('tour engine', () => {
  it('walks forward and back, with progress', async () => {
    const { deps, log } = tourDeps()
    const t = createTour(STEPS3, deps)
    await t.start()
    expect(t.snapshot()).toMatchObject({ index: 0, total: 3, phase: 'ready', status: 'running' })
    expect(log).toContain('run:a')
    await t.next()
    expect(t.snapshot().index).toBe(1)
    await t.back()
    expect(t.snapshot().index).toBe(0)
  })
  it('a missing target never blocks: the step shows and says so', async () => {
    const t = createTour(STEPS3, tourDeps().deps)
    await t.start(1)
    expect(t.snapshot()).toMatchObject({ index: 1, missing: true, phase: 'ready' })
  })
  it('skipping while a step is still working drops that step\'s late result', async () => {
    let release
    const { deps } = tourDeps({ run: () => new Promise((r) => { release = r }) })
    const t = createTour(STEPS3, deps)
    t.start()
    await flush(); await flush()
    expect(t.snapshot().phase).toBe('action')
    await t.next()                                      // skip
    release()
    await flush()
    expect(t.snapshot().index).toBe(1)
    expect(t.snapshot().phase).toBe('ready')
  })
  it('pause holds the action between parts; resume continues', async () => {
    const parts = []
    const { deps } = tourDeps({ run: async (s, ctl) => { for (let i = 0; i < 3; i++) { await ctl.whilePaused(); if (ctl.cancelled()) return; parts.push(i); await flush() } } })
    const t = createTour(STEPS3, deps)
    const done = t.start()
    await flush()
    t.pause()
    const n = parts.length
    await flush(); await flush()
    expect(parts.length).toBe(n)
    t.resume()
    await done
    expect(parts).toEqual([0, 1, 2])
  })
  it('replay re-runs the step, restart resets the demo, the summary ends the tour, exit stops audio', async () => {
    const { deps, log } = tourDeps()
    const t = createTour(STEPS3, deps)
    await t.start()
    await t.replay()
    expect(log.filter((x) => x === 'run:a').length).toBe(2)
    await t.restart()
    expect(log).toContain('reset')
    await t.start(2)
    expect(t.snapshot().status).toBe('done')
    t.exit()
    expect(t.snapshot().status).toBe('exited')
    expect(log[log.length - 1]).toBe('stop')
  })
})

describe('router: the demo never needs a server', () => {
  beforeEach(async () => { sessionStorage.clear(); enterDemo(); await loadDemoData() })
  afterEach(() => { exitDemo() })

  it('answers GETs from the captured fixtures, with ignorable query parameters', async () => {
    const r = await demoResponse('GET', `/api/school/classes/${ids.class}?session=abc`)
    expect(r.status).toBe(200)
    expect(r.json.name).toBe(data.fixtures[`GET /api/school/classes/${ids.class}`].name)
    expect((await demoResponse('GET', `/api/core/students/${ids.student}/journey?seen=true`)).status).toBe(200)
  })
  it('an unknown GET is a 404 and is recorded (the smoke test fails on it)', async () => {
    const before = demoMisses.length
    const r = await demoResponse('GET', '/api/nothing/here')
    expect(r.status).toBe(404)
    expect(demoMisses.length).toBe(before + 1)
    demoMisses.length = before
  })
  it('writes outside the demo script are refused and change nothing', async () => {
    const before = JSON.stringify(demoState())
    const r = await demoResponse('POST', '/api/school/classes', { grade: '9' })
    expect(r.status).toBe(403)
    expect(r.json.detail).toMatch(/Not available in the demo/)
    expect(JSON.stringify(demoState())).toBe(before)
  })
  it('enrolling students changes only demo state, and Reset removes them', async () => {
    const r = await demoResponse('POST', `/api/school/classes/${ids.class}/roster`, { text: '9, Nikhil Rao\n10, Pooja Nair\n1, Asha Verma' })
    expect(r.json).toMatchObject({ created: 2, existing: 1 })
    const cls = (await demoResponse('GET', `/api/school/classes/${ids.class}`)).json
    expect(cls.students.map((s) => s.name)).toEqual(expect.arrayContaining(['Nikhil Rao', 'Pooja Nair']))
    expect(data.fixtures[`GET /api/school/classes/${ids.class}`].students.some((s) => s.name === 'Nikhil Rao')).toBe(false)   // fixture untouched
    resetDemoState()
    const again = (await demoResponse('GET', `/api/school/classes/${ids.class}`)).json
    expect(again.students.some((s) => s.name === 'Nikhil Rao')).toBe(false)
  })
  it('a parent message appears for the parent and the teacher', async () => {
    await demoResponse('POST', `/api/family/${ids.parent}/child/${ids.student}/message`, { text: 'Asha will be absent on Friday.' })
    const comm = (await demoResponse('GET', `/api/family/${ids.parent}/child/${ids.student}/communication`)).json
    expect(comm.messages[0].text).toBe('Asha will be absent on Friday.')
    const teacher = (await demoResponse('GET', '/api/agent/messages/teacher')).json
    expect(teacher[0].text).toBe('Asha will be absent on Friday.')
  })
  it('the voice confirmation ("haan") sends the read-back message, in demo state only', async () => {
    const conv = data.conversations.parent.turns
    for (const t of conv) await demoResponse('POST', '/api/agent/turn', { role: 'parent', text: t.user })
    expect(demoState().messages[0].text).toBe(conv[1].res.data.pending.text)
  })
  it('sessions are fake demo tokens; voice turns carry their clip ids', async () => {
    const s = await demoResponse('POST', '/api/auth/session', { role: 'student', user_id: ids.student })
    expect(s.json.token).toBe('demo-session')
    const r = await demoResponse('POST', '/api/agent/turn', { role: 'student', text: data.conversations.student.turns[0].user })
    expect(r.json.demo_audio).toBe('s-a0')
  })
})

describe('fetch guard and isolation', () => {
  afterEach(() => { exitDemo() })
  it('in the demo, fetch("/api/..") is answered in the browser and the network is never used', async () => {
    const real = vi.fn(() => Promise.resolve(new Response('{}')))
    window.fetch = real
    delete window.__pramanaDemoGuard
    installFetchGuard()
    enterDemo()
    const r = await window.fetch('/api/agent/status')
    expect(r.status).toBe(200)
    expect((await r.json()).gnani).toBeTruthy()
    const tts = await window.fetch('/api/voice/tts', { method: 'POST', body: '{}' })
    expect(tts.status).toBe(403)
    expect(real).not.toHaveBeenCalled()
    expect(() => new window.WebSocket('ws://localhost/api/voice/stream')).toThrow(/not used in the demo/)
    exitDemo()
    await window.fetch('/api/agent/status')
    expect(real).toHaveBeenCalledTimes(1)                   // outside the demo: the real server, as before
  })
  it('the demo flag is per tab and exiting removes every demo key, leaving the real app\'s keys alone', () => {
    localStorage.setItem('pramana.session', '{"role":"teacher","id":"real"}')
    enterDemo()
    expect(isDemo()).toBe(true)
    exitDemo()
    expect(isDemo()).toBe(false)
    expect(Object.keys(sessionStorage).filter((k) => k.startsWith('pramana.demo'))).toEqual([])
    expect(localStorage.getItem('pramana.session')).toBe('{"role":"teacher","id":"real"}')
    localStorage.clear()
  })
})

describe('consistency: data, audio and tour agree', () => {
  const audioDir = path.resolve(__dirname, '../../public/demo/audio')
  it('every conversation line has a recorded clip that speaks exactly that text', () => {
    for (const [role, conv] of Object.entries(data.conversations)) {
      conv.turns.forEach((t, i) => {
        expect(manifest[`${role[0]}-u${i}`]?.text, `${role} user ${i}`).toBe(t.user)
        expect(manifest[`${role[0]}-a${i}`]?.text, `${role} reply ${i}`).toBe(t.res.say)
      })
    }
  })
  it('every clip file exists and is served locally', () => {
    for (const [id, m] of Object.entries(manifest)) {
      expect(m.src.startsWith('/demo/audio/'), id).toBe(true)
      expect(fs.existsSync(path.join(audioDir, m.src.split('/').pop())), id).toBe(true)
    }
  })
  it('tour steps use real pages, existing clips and existing conversation turns', () => {
    for (const s of STEPS) {
      if (s.page) expect(NAV[s.role].some((n) => n[0] === s.page), `${s.id}: ${s.page}`).toBe(true)
      if (s.clip) { expect(manifest[s.clip], s.id).toBeTruthy(); expect(s.body).toBe(manifest[s.clip].text) }
      if (s.action === 'voice') expect(s.turns[1] < data.conversations[s.role].turns.length, s.id).toBe(true)
    }
    expect(stepsFor('teacher').every((s) => s.section === 'teacher' || s.id === 'finale')).toBe(true)
  })
  it('what the tour says happened is what the engine actually said', () => {
    const st = data.conversations.student.turns
    expect(st[2].res.evidence.kind).toBe('misconception')
    expect(st[2].res.move.misconception).toBe('pct-is-amount')
    expect(st.some((t) => t.res.move?.action === 'transfer')).toBe(true)
    expect(data.conversations.teacher.turns[0].res.say).toContain('Rohan')
    expect(data.conversations.teacher.turns[1].res.say).toMatch(/bhej doon\?/i)
    expect(data.conversations.parent.turns[2].res.data.sent).toBeTruthy()
  })
  it('Asha\'s mastery is the same for the student, the teacher and the parent', () => {
    const f = data.fixtures
    const student = Object.fromEntries(f[`GET /api/guru/students/${ids.student}/state`].mastery.map((m) => [m.concept_id, m.mastery]))
    const teacher = Object.fromEntries(f[`GET /api/guru/teacher/students/${ids.student}`].mastery.map((m) => [m.concept_id, m.mastery]))
    expect(teacher).toEqual(student)
    const parent = Object.values(f[`GET /api/family/${ids.parent}/child/${ids.student}/journey`].chapters).flat()
    const assessed = parent.filter((c) => c.mastery != null)
    expect(assessed.length).toBeGreaterThan(0)
    for (const c of assessed) expect(Math.abs(c.mastery - student[c.concept_id]), c.concept_id).toBeLessThan(0.011)
  })
  it('the demo data is fictional and keyless', () => {
    expect(data.meta.school).toMatch(/fictional/)
    const text = JSON.stringify(data)
    expect(text).not.toMatch(/AIza[0-9A-Za-z_-]{20,}|sk-ant-|gsk_[0-9A-Za-z]{20,}/)
  })
})
