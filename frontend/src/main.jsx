import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'
import './lab.css'
import './school.css'
import { escapeClosesDialogs, watchFieldLabels } from './a11y.js'
import { installFetchGuard } from './demo/router.js'

installFetchGuard()            // inert unless Demo Mode is on; then no request leaves the browser

createRoot(document.getElementById('root')).render(<App />)
watchFieldLabels()
escapeClosesDialogs()

// Offline Mode: keep the app shell available without internet
if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}))
}
