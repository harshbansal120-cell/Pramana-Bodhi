import React, { useEffect, useState } from 'react'
import { api } from '../api.js'

// The student's speaking coach. Guru listens to how a line is read or an idea is explained and scores five
// things from the audio and the transcript; the conversation itself runs through the voice dock.

const DIMS = [
  ['pronunciation', 'Pronunciation', 'Words came through as meant'],
  ['articulation', 'Clarity', 'Crisp, clear words'],
  ['fluency', 'Fluency', 'Smooth pace, few pauses or umms'],
  ['expressiveness', 'Expression', 'Voice rises and falls with meaning'],
  ['coherence', 'Coherence', 'Ideas in order, with reasons'],
]
const KIND = { read: 'Read aloud', twister: 'Tongue twister', expressive: 'Read with feeling', explain: 'Say it in your own words', words: 'Say these words' }
const color = (v) => (v == null ? '#e6e0d6' : v < 50 ? '#e5796b' : v < 70 ? '#eeb155' : v < 85 ? '#b5cf6b' : '#5fb37a')

export default function Speaking({ student, agent }) {
  const [prof, setProf] = useState(null)
  const last = [...agent.turns].reverse().find((t) => t.res?.data?.speech)?.res.data.speech
  useEffect(() => { api.get(`/api/agent/speech/${student.id}`).then(setProf).catch(() => {}) }, [student.id, agent.turns.length])
  const task = last ? last.task : prof?.task
  const result = last?.result
  const f = result?.details?.features
  const fl = result?.details?.fluency
  return (
    <div className="page speaking">
      <h1>Speaking practice</h1>
      <p className="lead">Say “I want to practise speaking”, “meri pronunciation check karo” or “expression ke saath padhna sikhao”. Guru gives you a line,
        listens, and tells you one thing you did well and one thing to try next.</p>
      {task ? (
        <div className="card speak-task">
          <small className="muted">{KIND[task.kind]}</small>
          <p className="speak-line">{task.text}</p>
          <small className="muted">{agent.live ? 'Read it aloud when Guru stops talking.' : 'Tap the microphone below, then read it aloud.'} Say “next” for another, or “stop”.</small>
        </div>
      ) : (
        <div className="card center">
          <button onClick={() => agent.send('I want to practise speaking')}>Start speaking practice</button>
        </div>
      )}
      {result && (
        <div className="card">
          <h3>Your last try</h3>
          <p className="small"><b>Guru heard:</b> “{result.heard}”</p>
          {DIMS.map(([k, label, hint]) => (
            <div key={k} className="g-mastery">
              <div className="row"><small className="grow">{label} <span className="muted">· {hint}</span></small><small>{result.scores[k] ?? 'not measured'}</small></div>
              <div className="bar"><div style={{ width: `${result.scores[k] ?? 0}%`, background: color(result.scores[k]) }} /></div>
            </div>
          ))}
          {last.coach?.model_words?.length > 0 && <p className="small">Practise: <b>{last.coach.model_words.join(', ')}</b></p>}
          <p className="small muted">
            {fl?.wpm ? `${fl.wpm} words a minute · ` : ''}{fl ? `${fl.fillers} filler words · ` : ''}
            {f?.long_pauses != null ? `${f.long_pauses} long pauses · ` : ''}
            {f?.pitch_sd_st != null ? `pitch movement ${f.pitch_sd_st} semitones · ` : ''}
            {f?.snr_db != null ? `voice ${Math.round(f.snr_db)} dB above background` : 'no audio measured (typed)'}
          </p>
        </div>
      )}
      {prof && prof.attempts > 0 && (
        <div className="card">
          <h3>Over time <small className="muted">{prof.practice_attempts} practice tries, plus longer things you said in lessons</small></h3>
          <div className="grid five">
            {DIMS.map(([k, label]) => {
              const d = prof.dims[k]
              return (
                <div key={k} className="stat"><b style={{ color: color(d.avg) }}>{d.avg ?? '–'}</b>
                  <small>{label}{d.trend ? ` · ${d.trend}` : ''}</small></div>
              )
            })}
          </div>
        </div>
      )}
      <p className="small muted">How it works: pronunciation compares the words Guru heard with the words in the line (Hindi and English spellings
        count as the same word). Expression is measured from how much your pitch and loudness move. Nothing here guesses: a skill that a try
        can't show is marked “not measured”.</p>
    </div>
  )
}
