import React, { useState } from 'react'
import { Icon } from '../components/ui.jsx'
import { isDemo } from '../demo/state.js'

// The voice bar shown on every page. Voice is the primary interface: from any screen a user can ask a
// question, change topic, open another screen, send a message or record their voice just by talking.
// Typing is the fallback, not the default.

const STATE_LABEL = {
  idle: 'Tap once, then just talk', listening: 'Listening… just speak', hearing: 'Hearing you…', thinking: 'Thinking…',
  speaking: 'Speaking: say “stop” or “ruko” to interrupt',
}

const SPEECH_LANGS = [['hinglish', 'Hinglish'], ['hi', 'हिन्दी'], ['en', 'English'], ['mr', 'मराठी'], ['bn', 'বাংলা'], ['ta', 'தமிழ்'],
  ['te', 'తెలుగు'], ['kn', 'ಕನ್ನಡ'], ['ml', 'മലയാളം'], ['gu', 'ગુજરાતી'], ['pa', 'ਪੰਜਾਬੀ'], ['or', 'ଓଡ଼ିଆ']]

export default function VoiceDock({ agent, placeholder, compact, role }) {
  const [text, setText] = useState('')
  const submit = () => { if (text.trim()) { agent.send(text); setText('') } }
  const lvl = Math.min(1, agent.level * 18)
  const cap = agent.capture
  return (
    <div className={`voice-dock ${compact ? 'compact' : ''} ${cap ? 'capturing' : ''}`}>
      <button className={`dock-orb s-${agent.state} ${agent.live ? 'live' : ''}`} onClick={agent.toggle}
        title={agent.live ? 'Stop listening' : 'Start a hands-free conversation'} aria-label={agent.live ? 'Stop listening' : 'Start talking'}
        style={{ '--lvl': lvl }}>
        <span className="dock-orb-core">{agent.live ? <span aria-hidden="true">■</span> : <Icon name="mic" size={26} />}</span>
      </button>
      <div className="dock-mid">
        {cap ? (
          <div className="dock-capture">
            <small>Recording your voice · line {cap.line + 1} of {cap.lines.length}{cap.line === 0 ? ' · your consent' : ''}</small>
            <b>“{cap.lines[cap.line]}”</b>
            <small className="muted">{agent.live ? (agent.state === 'speaking' ? 'Listen first, then read the line aloud.' : 'Read the line aloud now.')
              : 'Tap the microphone, then read the line aloud.'}</small>
          </div>
        ) : (
          <div className="dock-state">
            <b>{agent.live ? STATE_LABEL[agent.state] : STATE_LABEL.idle}</b>
            {isDemo() ? (                           // the demo plays recordings: no provider diagnostics to show
              <small className="muted">Demo mode · recorded Gnani voices · replies captured from the real engine</small>
            ) : role !== 'teacher' ? (               // students and parents: no provider or model jargon
              <small className="muted">{agent.voice ? `${agent.voice.label} · ` : ''}Speak or type in any language{agent.speed !== 1 ? ` · ${agent.speed < 1 ? 'slower' : 'faster'} voice` : ''}</small>
            ) : (
            <small className="muted">
              {agent.voice ? `${agent.voice.label} · ` : ''}
              {agent.provider === 'live' ? 'Gemini Live' : agent.gnani ? 'Gnani Prisma v3 · Timbre v3' : agent.status?.voice === 'live' ? 'Gemini Live (tap to start)' : 'Browser speech'}
              {agent.brainHealth
                ? (agent.brainHealth.ai ? ` · understood by AI (${(agent.brainHealth.spec || '').split(':')[1] || 'model'})` : ' · basic rules only')
                : agent.status?.brain?.ready ? ' · understands any phrasing' : ' · basic understanding (no LLM key)'}
              {agent.speed !== 1 ? ` · ${agent.speed < 1 ? 'slower' : 'faster'} voice` : ''}
              {agent.brainHealth && !agent.brainHealth.ai && <span className="dock-warn" title={agent.brainHealth.reason}> ⚠ {agent.brainHealth.reason}</span>}
            </small>
            )}
          </div>
        )}
        {agent.caption && agent.state !== 'idle' && !cap && <div className="dock-caption">{agent.caption}</div>}
        {agent.error && <div className="dock-error">{agent.error}</div>}
        {!cap && (
          <div className="dock-type">
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder || '…or type in any language'}
              onKeyDown={(e) => { if (e.key === 'Enter') submit() }} />
            <button onClick={submit} disabled={!text.trim() || agent.state === 'thinking'}>Send</button>
          </div>
        )}
      </div>
      <div className="dock-opts">
        {cap && <button className="ghost small" onClick={agent.cancelCapture}>Stop recording</button>}
        <label className="check-row"><input type="checkbox" checked={agent.voiceOut} onChange={(e) => agent.setVoiceOut(e.target.checked)} /> Speak replies</label>
        <select value={agent.speechLang} onChange={(e) => agent.setSpeechLang(e.target.value)} title="Language Guru listens for and speaks (it also follows what you speak)">
          {SPEECH_LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        {agent.state === 'speaking' && <button className="ghost small" onClick={agent.stopSpeaking}>Stop voice</button>}
      </div>
    </div>
  )
}
