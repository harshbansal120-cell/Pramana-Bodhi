// Demo Mode audio: ONE controller for every prerecorded clip, so two clips never play over each other.
//
// - play(id) stops whatever is playing and starts the clip. It resolves 'ended' | 'stopped' | 'missing' | 'muted'.
// - Every play gets a new epoch; callbacks from an older clip (ended, timeupdate, a late play() rejection) are ignored.
// - When the browser blocks autoplay (no user gesture yet), the clip waits in state 'blocked': the UI shows a Play
//   button that calls retry() inside the click, and the same play() promise then continues. Nothing is skipped silently.
// - Muted: clips are not played; play() resolves after a short pause so captions and the tour still flow.
// The clips are bundled files (frontend/public/demo/audio). No speech service is ever called.
import manifest from './audio.json'

export const CLIPS = manifest

function makeController({ createAudio = (src) => new Audio(src), silentMs = 900 } = {}) {
  let audio = null
  let epoch = 0
  let pending = null            // {id, resolve, epoch} while blocked or playing
  let state = 'idle'            // idle | playing | paused | blocked
  let muted = false
  let current = null
  const listeners = new Set()
  const emit = () => listeners.forEach((fn) => { try { fn(snapshot()) } catch { /* a listener failed */ } })
  const snapshot = () => ({ state, current, muted, epoch })
  const set = (s, id = current) => { state = s; current = id; emit() }

  const finish = (e, result) => {
    if (e !== epoch || !pending) return
    const p = pending
    pending = null
    if (audio) { audio.onended = null; audio.ontimeupdate = null; audio.onerror = null }
    set('idle', null)
    p.resolve(result)
  }

  const start = (e) => {
    if (e !== epoch || !audio) return
    const p = audio.play()
    set('playing')
    if (p && typeof p.catch === 'function') {
      p.catch((err) => {
        if (e !== epoch) return
        if (err && err.name === 'NotAllowedError') set('blocked')     // waits for retry() from a click
        else finish(e, 'missing')
      })
    }
  }

  return {
    clip: (id) => manifest[id] || null,
    /** Play a clip; resolves when it ends, is stopped or replaced, or cannot be played. */
    play(id, { onProgress } = {}) {
      this.stop()
      const e = ++epoch
      const meta = manifest[id]
      return new Promise((resolve) => {
        pending = { id, resolve, epoch: e }
        if (!meta) { finish(e, 'missing'); return }
        if (muted) {
          set('playing', id)
          onProgress?.(1)
          setTimeout(() => finish(e, 'muted'), silentMs)
          return
        }
        audio = createAudio(meta.src)
        current = id
        audio.onended = () => { onProgress?.(1); finish(e, 'ended') }
        audio.onerror = () => finish(e, 'missing')
        audio.ontimeupdate = () => { if (e === epoch && audio.duration) onProgress?.(Math.min(1, audio.currentTime / audio.duration)) }
        start(e)
      })
    },
    /** Called from a click after autoplay was blocked. */
    retry() { if (state === 'blocked' && audio) start(epoch) },
    pause() { if (state === 'playing' && audio) { audio.pause(); set('paused') } },
    resume() { if (state === 'paused' && audio) start(epoch) },
    stop() {
      const e = epoch
      if (audio) { try { audio.pause() } catch { /* not started */ } }
      if (pending) finish(e, 'stopped')
      audio = null
      if (state !== 'idle') set('idle', null)
    },
    setMuted(m) { muted = !!m; if (muted && audio) this.stop(); emit() },
    get muted() { return muted },
    get state() { return state },
    /** Resolves when nothing is playing (or blocked) any more. */
    whenIdle() {
      if (state === 'idle') return Promise.resolve()
      return new Promise((resolve) => {
        const off = this.subscribe((s) => { if (s.state === 'idle') { off(); resolve() } })
      })
    },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn) },
  }
}

export const createAudioController = makeController
export const demoAudio = makeController()
