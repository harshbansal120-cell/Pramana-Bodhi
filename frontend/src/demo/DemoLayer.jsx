// Demo Mode on screen: the "Demo mode" banner, the guided tour (highlight + anchored popup + controls) and the
// completion summary. It drives the real app (sign in as a demo user, open pages, the voice agent) and never the server.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { demoAudio } from './audio.js'
import { demoData, demoScenario, loadDemoData } from './router.js'
import { exitDemo, resetDemoState } from './state.js'
import { createTour } from './tourEngine.js'
import { SECTIONS, stepsFor } from './tours.js'
import './demo.css'

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const visible = (el) => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden'

function findVisible(selector) {
  for (const sel of selector.split(',').map((s) => s.trim()).filter(Boolean)) {
    const el = [...document.querySelectorAll(sel)].find(visible)
    if (el) return el
  }
  return null
}

async function waitForTarget(selector, ms) {
  const until = Date.now() + ms
  for (;;) {
    const el = findVisible(selector)
    if (el || Date.now() > until) return el
    await sleep(120)
  }
}

function useAudioState() {
  const [s, setS] = useState({ state: demoAudio.state, muted: demoAudio.muted })
  useEffect(() => demoAudio.subscribe((x) => setS({ state: x.state, muted: x.muted })), [])
  return s
}

// where the popup goes: below the target, else above, else centred; a bottom sheet on narrow screens
function placement(rect, box) {
  const vw = window.innerWidth
  const vh = window.innerHeight
  if (vw < 640 || !rect) return null
  const w = Math.min(380, vw - 24)
  const h = box?.offsetHeight || 240
  const left = Math.max(12, Math.min(rect.left + rect.width / 2 - w / 2, vw - w - 12))
  if (rect.bottom + 12 + h < vh) return { top: rect.bottom + 12, left, width: w }
  if (rect.top - 12 - h > 0) return { top: rect.top - 12 - h, left, width: w }
  const side = rect.right + 12 + w < vw ? rect.right + 12 : rect.left - 12 - w
  if (side > 0) return { top: Math.max(12, Math.min(rect.top, vh - h - 12)), left: side, width: w }
  return null
}

export default function DemoLayer({ role, page, pick, setPage, agent }) {
  const section = useMemo(() => { try { return sessionStorage.getItem('pramana.demo.tour') || 'all' } catch { return 'all' } }, [])
  const steps = useMemo(() => stepsFor(section), [section])
  const ctx = useRef({})
  ctx.current = { role, page, pick, setPage, agent }
  const turnsAt = useRef({})                     // voice step id -> conversation length when it first ran (for replays)
  const [snap, setSnap] = useState({ index: -1, step: null, total: steps.length, status: 'idle', phase: 'enter', missing: false })
  const [rect, setRect] = useState(null)
  const [ready, setReady] = useState(false)
  const audio = useAudioState()
  const popRef = useRef(null)
  const headRef = useRef(null)

  const tour = useMemo(() => createTour(steps, {
    async prepare(step) {
      await loadDemoData()
      const c = ctx.current
      if (step.role && c.role !== step.role) {
        await c.pick(step.role, demoData().users[step.role])
        await sleep(700)
      }
      if (step.page && ctx.current.page !== step.page) { ctx.current.setPage(step.page); await sleep(500) }
      document.querySelector('.main-scroll')?.scrollTo?.({ top: 0 })
      if (step.action === 'voice') {
        const a = ctx.current.agent
        if (turnsAt.current[step.id] === undefined) turnsAt.current[step.id] = a.turns.length
        else a.setTurns((t) => t.slice(0, turnsAt.current[step.id]))          // replaying: the thread goes back too
        demoScenario().seek(step.role, step.turns[0])
      }
    },
    findTarget: waitForTarget,
    async run(step, ctl) {
      if (step.action === 'narrate') { await demoAudio.play(step.clip); return }
      if (step.action === 'do') { await step.run(); return }
      if (step.action === 'voice') {
        for (let i = step.turns[0]; i <= step.turns[1]; i++) {
          await ctl.whilePaused()
          if (ctl.cancelled()) return
          const line = await ctx.current.agent.demoTalk()
          if (!line || ctl.cancelled()) return
          await sleep(60)
          await demoAudio.whenIdle()                 // the reply's clip
          await sleep(450)
        }
      }
    },
    stopAudio: () => demoAudio.stop(),
    pauseAudio: () => demoAudio.pause(),
    resumeAudio: () => demoAudio.resume(),
    reset() {
      resetDemoState()
      demoScenario()?.reset()
      turnsAt.current = {}
      ctx.current.agent.setTurns([])
    },
  }), [steps])

  useEffect(() => tour.subscribe(setSnap), [tour])
  useEffect(() => { loadDemoData().then(() => { setReady(true); tour.start(0) }); return () => tour.exit() }, [tour])

  // follow the target while the page moves
  const target = snap.step && (snap.phase === 'ready' && snap.step.afterTarget ? snap.step.afterTarget : snap.step.target)
  useEffect(() => {
    if (!target || snap.status === 'exited') { setRect(null); return undefined }
    let el = null
    const measure = () => {
      if (!el || !document.contains(el) || !visible(el)) el = findVisible(target)
      const r = el?.getBoundingClientRect()
      setRect((old) => (r ? (old && old.top === r.top && old.left === r.left && old.width === r.width && old.height === r.height ? old
        : { top: r.top, left: r.left, width: r.width, height: r.height, bottom: r.bottom, right: r.right }) : null))
    }
    const first = findVisible(target)
    if (first) { first.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }); el = first }
    measure()
    const id = setInterval(measure, 300)
    window.addEventListener('resize', measure)
    window.addEventListener('scroll', measure, true)
    return () => { clearInterval(id); window.removeEventListener('resize', measure); window.removeEventListener('scroll', measure, true) }
  }, [target, snap.index, snap.status])

  // focus the popup's heading when the step changes (keyboard and screen reader users follow along)
  useEffect(() => { if (snap.index >= 0) headRef.current?.focus({ preventScroll: true }) }, [snap.index])

  // keys: → next, ← back, P pause/resume, Esc pause (typing in a field is never intercepted)
  useEffect(() => {
    const onKey = (e) => {
      if (['exited', 'idle'].includes(snap.status)) return
      if (e.target.closest?.('input, textarea, select, [contenteditable=true]')) return
      if (e.key === 'ArrowRight') { e.preventDefault(); tour.next() }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); tour.back() }
      else if (e.key === 'p' || e.key === 'P') { snap.status === 'paused' ? tour.resume() : tour.pause() }
      else if (e.key === 'Escape' && snap.status === 'running') tour.pause()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tour, snap.status])

  const exitDemoMode = useCallback(() => {
    tour.exit()
    demoAudio.stop()
    exitDemo()
    window.location.reload()
  }, [tour])
  const resetAll = () => { tour.restart() }

  const step = snap.step
  const showTour = ready && step && !['exited', 'idle'].includes(snap.status)
  const pos = showTour && !snap.missing ? placement(rect, popRef.current) : null
  // narrow screens: a sheet, at the top when the highlighted part is in the lower half (so it is never covered)
  const sheetTop = !pos && rect && !step?.summary && rect.top + rect.height / 2 > window.innerHeight / 2
  const busy = snap.phase === 'action' || snap.phase === 'enter'
  const last = snap.index === snap.total - 1
  const sectionLabel = SECTIONS[step?.section]?.label

  return (
    <>
      <div className="demo-banner" role="region" aria-label="Demo mode">
        <span className="demo-badge">Demo mode</span>
        <span className="demo-note">Fictional school · nothing is saved or sent</span>
        <span className="grow" />
        {snap.status === 'exited' && <button className="small" onClick={() => tour.start(Math.max(0, snap.index))}>Resume tour</button>}
        <button className="small ghost" onClick={resetAll} title="Undo everything done in the demo and start the tour again">Reset demo</button>
        <button className="small ghost" onClick={exitDemoMode}>Exit demo</button>
      </div>

      {showTour && rect && !snap.missing && !step.summary && (
        <div className="demo-spot" aria-hidden="true"
          style={{ top: rect.top - 6, left: rect.left - 6, width: rect.width + 12, height: rect.height + 12 }} />
      )}

      {showTour && (
        <div ref={popRef} className={`demo-pop ${pos ? 'anchored' : 'sheet'} ${sheetTop ? 'top' : ''} ${step.summary ? 'summary' : ''}`} role="dialog" aria-modal="false"
          aria-labelledby="demo-pop-title" style={pos || undefined}>
          <div className="demo-progress" aria-label={`Step ${snap.index + 1} of ${snap.total}`}>
            <div style={{ width: `${((snap.index + 1) / snap.total) * 100}%` }} />
          </div>
          <small className="muted">Step {snap.index + 1} of {snap.total}{sectionLabel ? ` · ${sectionLabel}` : ''}</small>
          <h3 id="demo-pop-title" ref={headRef} tabIndex={-1}>{step.title}</h3>
          <p>{step.body}</p>
          {snap.missing && <p className="note info small">This part isn’t visible on this screen size. You can read about it here, or go to the next step.</p>}
          {step.after && snap.phase === 'ready' && <p className="demo-after"><b>What happened: </b>{step.after}</p>}
          {step.summary && (
            <ul className="demo-summary">
              {['student', 'teacher', 'parent'].filter((s) => steps.some((x) => x.section === s)).map((s) => (
                <li key={s}><b>{SECTIONS[s].label}</b> ({SECTIONS[s].who}): {steps.filter((x) => x.section === s && x.action !== 'narrate').map((x) => x.title).join(' · ')}</li>
              ))}
            </ul>
          )}
          {audio.state === 'blocked' && (
            <button className="demo-play" onClick={() => demoAudio.retry()}>▶ Play the audio</button>
          )}
          <div className="sr-only" aria-live="polite">{busy && audio.state === 'playing' ? 'Playing audio' : snap.status === 'paused' ? 'Paused' : ''}</div>
          <div className="demo-controls">
            <button className="ghost small" onClick={() => tour.back()} disabled={snap.index === 0}>Back</button>
            <button className="ghost small" onClick={() => tour.replay()}>Replay</button>
            {busy && (snap.status === 'paused'
              ? <button className="ghost small" onClick={() => tour.resume()}>Resume</button>
              : <button className="ghost small" onClick={() => tour.pause()}>Pause</button>)}
            <button className="ghost small" onClick={() => demoAudio.setMuted(!audio.muted)} aria-pressed={audio.muted}>{audio.muted ? 'Sound off' : 'Sound on'}</button>
            <span className="grow" />
            {step.summary ? (<>
              <button className="ghost small" onClick={() => tour.restart()}>Restart tour</button>
              <button className="small" onClick={() => tour.exit()}>Explore on my own</button>
            </>) : (
              <button className="small" onClick={() => (last ? tour.exit() : tour.next())}>{busy ? 'Skip' : last ? 'Finish' : 'Next'}</button>
            )}
          </div>
          <div className="demo-controls minor">
            {!step.summary && <button className="link small" onClick={() => tour.restart()}>Restart</button>}
            <button className="link small" onClick={() => tour.exit()}>{step.summary ? 'Close' : 'Exit tour'}</button>
            {step.summary && <button className="link small" onClick={exitDemoMode}>Exit demo</button>}
          </div>
        </div>
      )}
    </>
  )
}
