import React from 'react'

// Shared building blocks for every role (docs/DESIGN_SYSTEM.md). Small on purpose: plain elements + the CSS tokens.

const PATHS = {
  home: 'M3 11.5 12 4l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z',
  learn: 'M12 3a5 5 0 0 1 5 5v3a5 5 0 0 1-10 0V8a5 5 0 0 1 5-5zm-7 8a7 7 0 0 0 14 0M12 18v3',
  book: 'M4 5.5C4 4.7 4.7 4 5.5 4H11v16H5.5A1.5 1.5 0 0 1 4 18.5zM20 5.5c0-.8-.7-1.5-1.5-1.5H13v16h5.5a1.5 1.5 0 0 0 1.5-1.5z',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  users: 'M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm13 9v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8',
  insight: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.8 1 1.5 1 2.5h6c0-1 .2-1.7 1-2.5A6 6 0 0 0 12 3z',
  chat: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z',
  plan: 'M8 3v3M16 3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z',
  heart: 'M12 20s-7-4.4-9-9a4.5 4.5 0 0 1 9-2.5A4.5 4.5 0 0 1 21 11c-2 4.6-9 9-9 9z',
  message: 'M4 5h16v11H8l-4 4z',
  school: 'M3 9l9-5 9 5-9 5zM7 11v5c0 1 2.2 3 5 3s5-2 5-3v-5',
  mic: 'M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zm-7 9a7 7 0 0 0 14 0M12 19v3',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  alert: 'M12 8v5M12 16.5h.01M10.3 3.9 2.6 17.4A2 2 0 0 0 4.3 20.4h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z',
  plus: 'M12 5v14M5 12h14',
  play: 'M7 5l12 7-12 7z',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7.4-3a7.4 7.4 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7.3 7.3 0 0 0-2-1.2L14.5 3h-5l-.4 2.6a7.3 7.3 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7.3 7.3 0 0 0 2 1.2l.4 2.6h5l.4-2.6a7.3 7.3 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z',
}

export function Icon({ name, size = 20, title }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === 'more' ? 3.2 : 1.9}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden={title ? undefined : true} role={title ? 'img' : undefined}>
      {title && <title>{title}</title>}
      <path d={PATHS[name] || PATHS.more} />
    </svg>
  )
}

/** Title, one plain sentence of purpose, and the page's main actions on the right. */
export function PageHeader({ title, purpose, children }) {
  return (
    <div className="page-head">
      <div className="grow"><h1>{title}</h1>{purpose && <p>{purpose}</p>}</div>
      {children}
    </div>
  )
}

/** What to do next instead of "No data found". */
export function EmptyState({ icon = 'plus', title, children, action, onAction }) {
  return (
    <div className="empty">
      <span className="empty-ic"><Icon name={icon} /></span>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action && <button onClick={onAction}>{action}</button>}
    </div>
  )
}

/** Accessible tabs: arrow keys move between tabs. */
export function Tabs({ tabs, value, onChange, label }) {
  const move = (e, i) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]
    onChange(next[0])
    setTimeout(() => document.getElementById(`tab-${next[0]}`)?.focus(), 0)
  }
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map(([id, text, count], i) => (
        <button key={id} id={`tab-${id}`} role="tab" aria-selected={value === id} tabIndex={value === id ? 0 : -1}
          onClick={() => onChange(id)} onKeyDown={(e) => move(e, i)}>
          {text}{count != null && <span className="muted"> ({count})</span>}
        </button>
      ))}
    </div>
  )
}

/** A status that never relies on colour alone: icon + words. kind: good | try | info | gold */
export function ProgressChip({ kind = 'info', children }) {
  const icon = { good: 'check', try: 'alert', info: 'chart', gold: 'heart' }[kind]
  return <span className={`pchip ${kind}`}><Icon name={icon} size={15} />{children}</span>
}

/** A number that explains itself; shows "—" with a reason instead of a misleading 0. */
export function Metric({ value, label, explain, onClick }) {
  const Tag = onClick ? 'button' : 'div'
  return (
    <Tag className={`metric ${onClick ? 'as-link' : ''}`} onClick={onClick}>
      <b>{value ?? '—'}</b><span>{label}</span>{explain && <small>{explain}</small>}
    </Tag>
  )
}

/** "2026-12-10" -> "Thu, 10 Dec" (in the reader's locale); "" for nothing. */
export function niceDate(d) {
  if (!d) return ''
  const dt = typeof d === 'number' ? new Date(d * 1000) : new Date(`${d}`.length === 10 ? `${d}T12:00:00` : d)
  if (Number.isNaN(dt.getTime())) return `${d}`
  return dt.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
}
