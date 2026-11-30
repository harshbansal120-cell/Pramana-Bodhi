// Demo Mode tour engine: which step is showing and what it is doing. No React and no DOM here, so it is unit-tested
// directly (demo.test.js). The screen side (DemoLayer.jsx) supplies the effects through `deps`:
//   prepare(step)               sign in as the step's role and open its page
//   findTarget(selector, ms)    the element the popup points at, or null (missing targets never block the tour)
//   run(step, ctl)              the step's action (narration, scripted voice turns, a visitor action); it should check
//                               ctl.cancelled() and await ctl.whilePaused() between parts
//   stopAudio(), pauseAudio(), resumeAudio(), reset()
//
// Every step change takes a new token; work from an older step (a slow page, a clip ending late) is dropped.

export function createTour(steps, deps) {
  let index = -1
  let status = 'idle'           // idle | running | paused | done | exited
  let phase = 'enter'           // enter | action | ready
  let missing = false
  let token = 0
  let pauseWaiters = []
  const listeners = new Set()
  const snapshot = () => ({ index, step: steps[index] || null, total: steps.length, status, phase, missing })
  const emit = () => { const s = snapshot(); listeners.forEach((fn) => fn(s)) }

  const releasePaused = () => { const w = pauseWaiters; pauseWaiters = []; w.forEach((r) => r()) }

  async function go(i) {
    if (i < 0 || i >= steps.length) return
    const my = ++token
    const live = () => my === token && status !== 'exited'
    deps.stopAudio?.()
    index = i
    phase = 'enter'
    missing = false
    releasePaused()
    status = 'running'                // moving to a step always un-pauses
    emit()
    const step = steps[i]
    try { await deps.prepare?.(step) } catch { /* a step that cannot prepare still shows its popup */ }
    if (!live()) return
    const el = step.target ? await deps.findTarget?.(step.target, 3000) : null
    if (!live()) return
    missing = !!step.target && !el
    phase = step.action ? 'action' : 'ready'
    emit()
    if (step.action) {
      const ctl = { cancelled: () => !live(), whilePaused: () => (status === 'paused' ? new Promise((r) => pauseWaiters.push(r)) : Promise.resolve()) }
      try { await deps.run?.(step, ctl) } catch { /* the action failed: the step stays usable, Next still works */ }
      if (!live()) return
      if (step.afterTarget) {
        const el2 = await deps.findTarget?.(step.afterTarget, 1500)
        if (!live()) return
        missing = !el2 && missing
      }
      phase = 'ready'
    }
    if (step.summary) status = 'done'
    emit()
  }

  return {
    start: (i = 0) => go(i),
    next() { if (index < steps.length - 1) return go(index + 1); status = 'done'; emit(); return Promise.resolve() },
    back() { return go(Math.max(0, index - 1)) },
    replay() { return go(Math.max(0, index)) },
    restart() { deps.reset?.(); return go(0) },
    jump(id) { const i = steps.findIndex((s) => s.id === id); return go(i < 0 ? 0 : i) },
    pause() { if (status !== 'running') return; status = 'paused'; deps.pauseAudio?.(); emit() },
    resume() { if (status !== 'paused') return; status = 'running'; deps.resumeAudio?.(); releasePaused(); emit() },
    exit() { token++; status = 'exited'; deps.stopAudio?.(); releasePaused(); emit() },
    snapshot,
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn) },
  }
}
