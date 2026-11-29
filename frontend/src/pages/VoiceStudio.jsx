import React, { useEffect, useState } from 'react'
import { api } from '../api.js'

// A teacher's own voice for Guru, and the phrases that make it sound like them.
// Everything here can also be done by voice ("meri awaaz record karo", "yeh phrase jodo: shabaash mere sher",
// "meri awaaz mein kuch bolo", "meri awaaz hata do"); this screen is for seeing it and the occasional tap.

const MOMENT_LABEL = { greeting: 'Greeting', praise: 'Praise', encourage: 'Encouraging', hint: 'With a hint', goodbye: 'Goodbye', any: 'Now and then' }
const SAY = [
  'Meri awaaz record karo',
  'Yeh phrase jodo, taareef ke liye: Shabaash mere sher',
  'Jab bachcha galti kare toh main bolti hoon: koi baat nahi, phir se try karo',
  'Meri awaaz mein kuch bolo',
  'Meri awaaz science ke bachchon ke liye bhi lagao',
]

function Persona({ p, opts, agent, reload }) {
  const [phrase, setPhrase] = useState('')
  const [moment, setMoment] = useState('praise')
  const [err, setErr] = useState('')
  const act = async (fn) => { setErr(''); try { await fn(); reload() } catch (e) { setErr(e.message) } }
  const add = () => act(async () => { await api.post(`/api/voice/personas/${p.id}/phrases`, { text: phrase, moment }); setPhrase('') })
  const del = (id) => act(() => fetch(`/api/voice/personas/${p.id}/phrases/${id}`, { method: 'DELETE' }))
  const takes = Object.keys(p.meta?.takes || {}).length
  const preview = () => agent.speak({ say: 'Bahut badhiya! Bilkul sahi jawab. Chalo, ab agla sawaal karte hain.', lang: 'hinglish',
    persona_id: p.id, voice: { label: p.has_clone ? `${p.teacher}'s voice (AI)` : `Stand-in voice for ${p.teacher}` } })
  return (
    <div className="card">
      <div className="row">
        <h3 className="grow">{p.subject[0].toUpperCase() + p.subject.slice(1)} <small className="muted">· {p.name}</small></h3>
        {p.active ? <span className="tag on">Students hear this voice</span>
          : <button className="ghost small" onClick={() => act(() => api.patch(`/api/voice/personas/${p.id}`, { active: true }))}>Use for {p.subject}</button>}
      </div>
      <div className="grid three">
        <div className="stat"><b>{p.has_clone ? 'Your voice' : 'Stand-in'}</b><small>{p.has_clone ? 'cloned from your recording' : takes ? `${takes} of 4 lines recorded` : 'not recorded yet'}</small></div>
        <div className="stat"><b>{p.sample_secs || 0}s</b><small>of your speech (needs {opts?.min_secs || 8}s)</small></div>
        <div className="stat"><b>{p.phrases.length}</b><small>phrases of yours</small></div>
      </div>
      {p.consent_at && <p className="small muted">Consent recorded in your own voice on {new Date(p.consent_at * 1000).toLocaleDateString()}: “{p.consent_text}”</p>}
      <div className="row wrap">
        <button onClick={() => agent.send(`Meri ${p.subject} wali awaaz record karo`)}>{p.has_clone ? 'Record again' : 'Record my voice'}</button>
        <button className="ghost" onClick={preview}>Hear it</button>
        {p.consent_at && <audio controls src={`/api/voice/personas/${p.id}/sample`} style={{ height: 32 }} />}
        <label className="row small">Speed
          <select value={p.speed} onChange={(e) => act(() => api.patch(`/api/voice/personas/${p.id}`, { speed: Number(e.target.value) }))}>
            {(opts?.speeds || [0.8, 1, 1.2]).map((s) => <option key={s} value={s}>{s < 1 ? 'Slower' : s > 1 ? 'Faster' : 'Normal'}</option>)}
          </select>
        </label>
        {!p.has_clone && (
          <label className="row small">Stand-in voice
            <select value={p.base_voice} onChange={(e) => act(() => api.patch(`/api/voice/personas/${p.id}`, { base_voice: e.target.value }))}>
              {(opts?.voices || []).map((v) => <option key={v}>{v}</option>)}
            </select>
          </label>
        )}
        <span className="grow" />
        <button className="ghost small danger" onClick={() => { if (window.confirm('Delete this voice, its recording and its phrases?')) act(() => fetch(`/api/voice/personas/${p.id}`, { method: 'DELETE' })) }}>Delete voice</button>
      </div>

      <h4>Your phrases <small className="muted">Guru adds them at the right moment; they never change an answer</small></h4>
      {p.phrases.length === 0 && <p className="muted small">None yet. Say “yeh phrase jodo…” or add one here.</p>}
      <div className="phrase-list">
        {p.phrases.map((x) => (
          <span key={x.id} className="phrase"><small>{MOMENT_LABEL[x.moment]}</small> {x.text}
            <button className="link" aria-label="Remove" onClick={() => del(x.id)}>×</button></span>
        ))}
      </div>
      <div className="row">
        <input className="grow" value={phrase} onChange={(e) => setPhrase(e.target.value)} placeholder="e.g. Shabaash mere sher!" onKeyDown={(e) => { if (e.key === 'Enter' && phrase.trim()) add() }} />
        <select value={moment} onChange={(e) => setMoment(e.target.value)}>
          {(opts?.moments || Object.keys(MOMENT_LABEL)).map((m) => <option key={m} value={m}>{MOMENT_LABEL[m]}</option>)}
        </select>
        <button disabled={!phrase.trim()} onClick={add}>Add</button>
      </div>
      {err && <p className="note bad">{err}</p>}
    </div>
  )
}

export default function VoiceStudio({ user, agent, refreshKey }) {
  const [list, setList] = useState(null)
  const [opts, setOpts] = useState(null)
  const [subject, setSubject] = useState('maths')
  const reload = () => api.get(`/api/voice/personas?teacher_id=${user.id}`).then(setList).catch(() => setList([]))
  useEffect(() => { api.get('/api/voice/personas/options').then(setOpts).catch(() => {}) }, [])
  useEffect(() => { reload() }, [user.id, refreshKey])  // eslint-disable-line react-hooks/exhaustive-deps
  const create = async () => { await api.post('/api/voice/personas', { teacher_id: user.id, subject }); reload() }
  return (
    <div className="page">
      <h1>My voice</h1>
      <p className="lead">Record yourself once and Guru talks to your students in your voice, with your own phrases, so learning feels like
        your class, not a bot. Students always see that it is an AI version of your voice. You can delete it at any time.</p>
      {opts && !opts.cloning && <p className="note warn">No Gnani key is set, so recordings are saved but the real voice clone can't be built yet. Until then a stand-in voice speaks with your phrases.</p>}
      <div className="card">
        <h3>Just say it <small className="muted">no typing needed</small></h3>
        <div className="row wrap">{SAY.map((s) => <button key={s} className="ghost small example" onClick={() => agent.send(s)}>“{s}”</button>)}</div>
      </div>
      {list?.map((p) => <Persona key={p.id} p={p} opts={opts} agent={agent} reload={reload} />)}
      <div className="card row">
        <span className="grow">Add a voice for another subject</span>
        <select value={subject} onChange={(e) => setSubject(e.target.value)}>
          {(opts?.subjects || ['maths']).map((s) => <option key={s}>{s}</option>)}
        </select>
        <button className="ghost" onClick={create}>Add</button>
      </div>
    </div>
  )
}
