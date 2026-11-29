import React from 'react'

// Drawings of a problem on its own numbers, from the backend's `visual` payload
// (interventions.visual): fraction strips, a 100-square grid, or a balance scale.

export function FractionBars({ bars, op }) {
  const W = 300, H = 26
  return (
    <div className="vis-bars">
      {bars.map((b, i) => (
        <div key={i} className="vis-bar-row">
          <svg width={W} height={H} role="img" aria-label={`${b.num} of ${b.den} parts shaded`}>
            {Array.from({ length: b.den }).map((_, k) => (
              <rect key={k} x={(k * W) / b.den + 1} y={1} width={W / b.den - 2} height={H - 2} rx={3}
                className={k < b.num ? 'vis-on' : 'vis-off'} />
            ))}
          </svg>
          <small>{b.label || `${b.num}/${b.den}`}</small>
          {i === 0 && bars.length > 1 && op && op !== '=' && <b className="vis-op">{op}</b>}
        </div>
      ))}
    </div>
  )
}

export function HundredGrid({ percent, whole }) {
  const cells = Array.from({ length: 100 })
  return (
    <div className="vis-grid-wrap">
      <svg width={150} height={150} role="img" aria-label={`${percent} of 100 squares shaded`}>
        {cells.map((_, i) => (
          <rect key={i} x={(i % 10) * 15 + 0.5} y={Math.floor(i / 10) * 15 + 0.5} width={14} height={14} rx={2}
            className={i < percent ? 'vis-on' : 'vis-off'} />
        ))}
      </svg>
      <small>{percent} of 100 squares · whole = {whole} · each square = {whole / 100}</small>
    </div>
  )
}

export function Balance({ a, b, c }) {
  return (
    <div className="vis-balance">
      <svg width={300} height={110} role="img" aria-label={`Balance: ${a} bags of x and ${b} coins equal ${c} coins`}>
        <line x1={150} y1={20} x2={150} y2={100} className="vis-stroke" />
        <line x1={40} y1={30} x2={260} y2={30} className="vis-stroke" />
        <rect x={20} y={40} width={110} height={44} rx={8} className="vis-pan" />
        <rect x={170} y={40} width={110} height={44} rx={8} className="vis-pan" />
        <text x={75} y={67} textAnchor="middle" className="vis-text">{a} × 🎒 + {b} ●</text>
        <text x={225} y={67} textAnchor="middle" className="vis-text">{c} ●</text>
      </svg>
      <small>Each bag holds x coins. Whatever you take off one pan, take off the other.</small>
    </div>
  )
}

export default function Visual({ v }) {
  if (!v) return null
  if (v.type === 'fraction_bars') return <FractionBars bars={v.bars} op={v.op} />
  if (v.type === 'hundred_grid') return <HundredGrid percent={v.percent} whole={v.whole} />
  if (v.type === 'balance') return <Balance a={v.a} b={v.b} c={v.c} />
  return null
}
