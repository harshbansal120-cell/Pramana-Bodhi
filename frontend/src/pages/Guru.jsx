import React, { useEffect, useRef, useState } from 'react'
import { api, masteryColor, pct } from '../api.js'
import Visual from '../Visuals.jsx'
import TeachCard from '../TeachCard.jsx'

// Guru (Pramāṇa Bodhi): the student's voice-first Socratic lesson, and the student's home screen.
// Speech in and out is handled by the shared voice agent (Gnani Prisma/Timbre, or browser speech); every
// utterance is understood by /api/agent/turn, so a student can say anything ("fractions nahi, percentage
// sikhao", "why do we flip it?", "exam se dar lag raha hai") and Guru responds sensibly.

const STARTERS = [
  ['Guruji, mujhe fractions samjhao', 'Fractions'],
  ['Teach me percentages', 'Percentages'],
  ['Mujhe equations sikhao', 'Linear equations'],
  ['Profit and loss samjhao', 'Profit and loss'],
  ['Teach me dividing fractions', 'Dividing fractions'],
]
const CHIPS = [
  ['Repeat', 'Please repeat that'], ['Simpler please', 'Thoda aasaan karo'], ['Hint', 'Ek hint do'], ['Why?', 'Why does this work?'],
  ['Cricket example', 'Explain this with a cricket example'], ['Market example', 'Sabzi market wala example do'],
  ["I don't know", "I don't know"],
]
const MOVE_LABEL = {
  advance: 'Correct: moving on', probe: 'Testing a hypothesis', remediate: 'Teaching the fix',
  recheck_arithmetic: 'Looks like a slip', confirm_number: 'Checking what was heard', ask_reasoning: 'Asking for reasoning',
  scaffold: 'Giving a hint', ask_repeat: 'Audio unclear', show_solution: 'Showing the solution', revisit: 'Revisiting a prerequisite',
  doubt: 'Answering a doubt', transfer: 'Testing transfer to a new setting', set_language: 'Switching language', retry_mistake: 'Re-testing an old mistake', chitchat: 'Talking', clarify: 'Asking what you meant', progress: 'Your progress', navigate: 'Opening a screen',
}
const EVIDENCE_LABEL = {
  correct: 'Correct answer', misconception: 'Matches a buggy rule', slip: 'Arithmetic slip', speech: 'Possible mishearing',
  unclear_audio: 'Low recognition confidence', dont_know: "Said they don't know", no_number: 'No number heard', unexplained: 'Wrong, unexplained',
}

function Lane({ l, openSource }) {
  return (
    <div className={`g-lane g-${l.lane}`}>
      {l.label && <span className="g-lane-label">{l.label}</span>}
      <p>{l.text}</p>
      {l.citation && (
        <button className="cite" onClick={() => openSource(l.citation.unit, l.citation.quote)}>Open source · {l.citation.unit.label}</button>
      )}
    </div>
  )
}

function Thinking({ last }) {
  if (!last) return <p className="muted">Guru's reasoning about your answers appears here.</p>
  const ev = last.evidence
  return (
    <div className="g-thinking">
      {last.understood && <div className="g-ev"><small>Understood as</small><b>{last.understood.action.replace(/_/g, ' ')}</b>
        <small className="muted">{last.understood.source === 'llm' ? 'by meaning (no fixed phrases)' : last.understood.source === 'fast' ? 'a spoken answer' : 'basic rules (no LLM)'}</small></div>}
      {ev && (
        <div className="g-ev">
          <small>Last answer</small>
          <b>{EVIDENCE_LABEL[ev.kind] || ev.kind}{ev.heard ? ` · heard ${ev.heard}` : ''}</b>
          {ev.slip && <small>Slip pattern: {ev.slip.replace(/_/g, ' ')}</small>}
          {ev.shaky_reasoning && <small className="warn-text">Right answer, but a stated step follows a buggy rule</small>}
          {ev.alternatives?.length > 0 && <small>Could be: {ev.alternatives.join(' or ')}</small>}
        </div>
      )}
      {last.move && <div className="g-move"><small>Next move</small><b>{MOVE_LABEL[last.move.action] || last.move.action}</b>
        {last.move.why && <small>{last.move.why}</small>}</div>}
      <h4>Hypotheses</h4>
      {(last.hypotheses || []).length === 0 && <p className="muted small">None yet. Guru never labels a misconception from one answer.</p>}
      {(last.hypotheses || []).map((h) => (
        <div key={h.misconception} className="g-hyp">
          <div className="row"><b className="grow">{h.name}</b><span className={`g-status s-${h.status}`}>{h.status.replace('_', ' ')}</span></div>
          <small className="muted">{h.belief}</small>
          <div className="bar"><div style={{ width: pct(h.posterior), background: h.status === 'confirmed' ? '#b3372b' : '#eeb155' }} /></div>
          <small className="muted">P = {h.posterior.toFixed(2)} · matched on {h.items_matched.length} item(s) · {h.probes} follow-up(s)</small>
        </div>
      ))}
    </div>
  )
}

export default function Guru({ student, openSource, agent, openLab }) {
  const [initial, setInitial] = useState(null)
  const teachHandler = useRef(null)
  useEffect(() => {
    agent?.setLocalHandler?.((text) => teachHandler.current?.(text) || null)
    return () => agent?.setLocalHandler?.(null)
  }, [agent])
  const registerTeach = (fn) => { teachHandler.current = fn; return () => { if (teachHandler.current === fn) teachHandler.current = null } }
  const speakText = (t) => agent?.speak?.({ say: t, lang: student.language === 'en' ? 'en' : 'hinglish' })
  const endRef = useRef()
  const loadedFor = useRef(null)

  useEffect(() => {
    api.get(`/api/guru/students/${student.id}/state`).then((st) => {
      setInitial({ mastery: st.mastery, concept: st.session?.concept || null })
      if (loadedFor.current !== student.id) {          // show earlier lesson turns once per student
        loadedFor.current = student.id
        const hist = st.turns.map((t) => ({ who: t.role === 'guru' ? 'agent' : 'user', text: t.text,
          res: t.role === 'guru' ? { say: t.text, lang: st.session?.lang } : null }))
        if (hist.length) agent.setTurns((cur) => [...hist, ...cur])
      }
    }).catch(() => {})
  }, [student.id])  // eslint-disable-line react-hooks/exhaustive-deps
  // keep the latest message at the bottom of the screen (on phones the progress panel comes after the conversation)
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [agent.turns, agent.state])

  const lastRes = [...agent.turns].reverse().find((t) => t.res?.mastery)?.res
  const lastTeachIdx = agent.turns.map((t) => !!t.res?.teach).lastIndexOf(true)
  const mastery = (lastRes || initial)?.mastery || []
  const fresh = agent.turns.filter((t) => t.who === 'user').length === 0 && !initial?.concept
  const restart = async () => {
    await api.post(`/api/guru/students/${student.id}/reset`)
    agent.stopSpeaking()
    agent.setTurns([])
    setInitial((l) => ({ mastery: l?.mastery, concept: null }))
  }

  return (
    <div className="page guru">
      <div className="guru-main">
        <h1>Guru <small className="muted">· voice lesson</small></h1>
        <p className="lead">Just talk to Guru, in English, Hindi or Hinglish, any way you like: ask for a topic, answer, ask a doubt,
          say you're stuck. Guru asks questions instead of giving answers and checks with a follow-up before deciding anything.</p>

        <div className="guru-thread">
          {fresh && (
            <div className="guru-welcome">
              <div className={`orb ${agent.live ? 'on' : ''}`} onClick={agent.toggle} title="Tap and speak">🎙</div>
              <p>Tap the microphone once and just start talking, for example <b>“Guruji, kal exam hai, fractions samjhao”</b>. Or pick a topic.</p>
              <div className="row wrap center">
                {STARTERS.map(([say, label]) => <button key={label} className="ghost" onClick={() => agent.send(say)}>{label}</button>)}
              </div>
            </div>
          )}
          {agent.turns.map((t, i) => t.who === 'user'
            ? <div key={i} className="bubble user">{t.text}</div>
            : (
              <div key={i} className="bubble assistant g-bubble">
                {(t.res?.lanes || [{ lane: 'question', text: t.text, label: '' }]).map((l, j) => <Lane key={j} l={l} openSource={openSource} />)}
                {t.res?.visual && <Visual v={t.res.visual} />}
                {t.res?.teach && <TeachCard card={t.res.teach} speak={speakText} register={i === lastTeachIdx ? registerTeach : null} />}
                {t.res?.trial_result && <span className={`chip ${t.res.trial_result.outcome ? 'up' : 'down'}`}>
                  {t.res.trial_result.label} {t.res.trial_result.outcome ? 'helped' : "didn't stick"} on a new question</span>}
                {t.res?.experiment && openLab && <button className="small" onClick={() => openLab({ experiment: t.res.experiment })}>🧪 Try it hands-on: {t.res.experiment.label}</button>}
                {t.res?.glossary?.length > 0 && t.res.display_lang && t.res.display_lang !== 'en' && (
                  <div className="g-gloss">{t.res.glossary.map((g) => <span key={g.en}><b>{g.en}</b> = {g.native}</span>)}</div>)}
                {t.res?.mastery_updates?.filter((u) => u.direct).map((u) => (
                  <span key={u.concept_id} className={`chip ${u.after >= u.before ? 'up' : 'down'}`}>
                    {u.name} {Math.round(u.before * 100)} → {Math.round(u.after * 100)}</span>
                ))}
                {t.res && <button className="ghost small" onClick={() => agent.replay(t.res)}>Listen</button>}
              </div>
            ))}
          {agent.state === 'thinking' && <div className="bubble assistant pending">Guru is thinking…</div>}
          <div ref={endRef} />
        </div>

        {!fresh && (
          <div className="row wrap chips-row">
            {CHIPS.map(([label, say]) => <button key={label} className="ghost small" disabled={agent.state === 'thinking'} onClick={() => agent.send(say)}>{label}</button>)}
            <button className="ghost small" onClick={restart}>New lesson</button>
          </div>
        )}
      </div>

      <aside className="guru-side">
        {lastRes && (
          <div className="card">
            <h3>How Guru read your answer</h3>
            <Thinking last={lastRes} />
          </div>
        )}
        <div className="card">
          <h3>What you know <small className="muted">from your answers so far</small></h3>
          {mastery.map((m) => (
            <div key={m.concept_id} className="g-mastery">
              <div className="row"><small className="grow">{m.name}</small><small>{m.attempts ? pct(m.mastery) : '–'}</small></div>
              <div className="bar"><div style={{ width: pct(m.mastery), background: m.attempts ? masteryColor(m.mastery) : '#e6e0d6' }} /></div>
            </div>
          ))}
        </div>
      </aside>
    </div>
  )
}
