import React, { useState } from 'react'
import { isDemo } from '../demo/state.js'

// Shown when the server runs without some provider keys (never in Demo Mode, which needs none).
// The app still works: lessons, diagnosis, mastery and class insights are computed by code; the voice brain uses
// its built-in rules and voice uses the browser. Each feature that needs a key says "No API key configured".
export default function KeyNotice({ status, where = 'app' }) {
  const [hidden, setHidden] = useState(() => { try { return sessionStorage.getItem('pramana.keynotice') === 'hidden' } catch { return false } })
  const [open, setOpen] = useState(false)
  const keys = status?.keys
  if (isDemo() || hidden || !keys || !keys.missing?.length) return null
  const none = !keys.any
  const hide = () => { setHidden(true); try { sessionStorage.setItem('pramana.keynotice', 'hidden') } catch { /* storage */ } }
  return (
    <div className={`key-notice on-${where}`} role="status">
      <div className="key-notice-row">
        <span>
          <b>{none ? 'No API key configured.' : 'Some API keys are not configured.'}</b>{' '}
          {none ? 'The app runs on its built-in rules and your browser’s voice; lessons, diagnosis and class insights work fully. '
            : 'Everything else works; '}
          Features that need a key say “No API key configured”.
          {where === 'welcome' && ' To try everything without keys, use the interactive demo.'}
        </span>
        <span className="key-notice-actions">
          <button className="link" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Hide details' : 'Details'}</button>
          <button className="link" onClick={hide}>Dismiss</button>
        </span>
      </div>
      {open && (
        <ul>
          {keys.missing.map((m) => <li key={m.env}><code>{m.env}</code> in <code>.env</code>: {m.enables}</li>)}
        </ul>
      )}
    </div>
  )
}
