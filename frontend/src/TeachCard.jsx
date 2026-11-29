import React, { useEffect, useState } from 'react'
import Visual from './Visuals.jsx'

// A step-through explanation: one sentence or two and one picture per step. "Next step", "previous", "show again"
// work by voice through `register` (the page's local voice handler), and every step can be read aloud.

export default function TeachCard({ card, speak, register, big = false, autoSpeak = false }) {
  const [i, setI] = useState(0)
  useEffect(() => { setI(0) }, [card])
  const steps = card?.steps || []
  const go = (n) => {
    const k = Math.max(0, Math.min(steps.length - 1, n))
    setI(k)
    if (speak && steps[k]) speak(steps[k].say)
    return steps[k]?.say
  }
  useEffect(() => {
    if (!register || !steps.length) return undefined
    return register((text) => {
      if (/\b(next step|aage dikhao|agla step|next picture|aage)\b/i.test(text)) return Promise.resolve({ say: go(i + 1) || '' })
      if (/\b(previous|pichhla|peeche|back one|last step)\b/i.test(text)) return Promise.resolve({ say: go(i - 1) || '' })
      if (/\b(start again|shuru se|from the start|phir se dikhao)\b/i.test(text)) return Promise.resolve({ say: go(0) || '' })
      if (/\b(all steps|poora|whole explanation|sab steps)\b/i.test(text)) return Promise.resolve({ say: steps.map((s) => s.say).join(' ') })
      return null
    })
  }, [card, i])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (autoSpeak && steps[0] && speak) speak(steps[0].say) }, [card])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!steps.length) return null
  const s = steps[i]
  return (
    <div className={`teach-card ${big ? 'big' : ''}`}>
      <div className="row"><b className="grow">{card.title}</b>
        {card.source === 'creative' && <span className="tag">written for you</span>}
        <small className="muted">step {i + 1} of {steps.length}</small></div>
      {card.hook && i === 0 && <p className="muted small">{card.hook}</p>}
      <div className="teach-dots">{steps.map((_, k) => <button key={k} className={`dot-btn ${k === i ? 'on' : ''}`} onClick={() => go(k)} aria-label={`Step ${k + 1}`} />)}</div>
      <p className="teach-say">{s.say}</p>
      {s.visual && <div className="teach-visual"><Visual v={s.visual} /></div>}
      <div className="row">
        <button className="ghost small" onClick={() => go(i - 1)} disabled={i === 0}>← Previous</button>
        {speak && <button className="ghost small" onClick={() => speak(s.say)}>🔊 Listen</button>}
        <button className="small" onClick={() => go(i + 1)} disabled={i === steps.length - 1}>Next step →</button>
      </div>
      <small className="muted">Say “next step”, “previous” or “start again”.</small>
    </div>
  )
}
