// Renders slides.js to a 16:9 HTML deck (one <section> per page) for printing to PDF with headless Chrome.
// All content is real text (selectable/extractable); diagrams are HTML boxes, not images.
const fs = require('fs')
const path = require('path')
const { SLIDES, META } = require('./slides.js')

const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
// **bold** and _italic_ inline markup
const md = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[\s(])_(.+?)_(?=[\s.,;:)!?]|$)/g, '$1<i>$2</i>')
const tag = (t) => (t ? `<span class="tag t-${t.toLowerCase()}">${esc(t)}</span>` : '')

// each block is one grid cell (title + its text/bullets stay together)
function blocks(list) {
  return (list || []).map((b) => `<div class="blk">${block(b)}</div>`).join('')
}
function block(b) {
  return [b].map((b) => {
    if (typeof b === 'string') return `<p>${md(b)}</p>`
    if (b.bullets) return `${b.title ? `<h4>${md(b.title)}</h4>` : ''}<ul>${b.bullets.map((x) => `<li>${md(x)}</li>`).join('')}</ul>`
    if (b.quote) return `<blockquote>${md(b.quote)}${b.by ? `<cite>${md(b.by)}</cite>` : ''}</blockquote>`
    if (b.callout) return `<div class="callout">${md(b.callout)}</div>`
    if (b.title) return `<h4>${md(b.title)} ${tag(b.tag)}</h4>${b.text ? `<p>${md(b.text)}</p>` : ''}`
    return ''
  }).join('')
}

function body(s) {
  switch (s.type) {
    case 'cover': return `
      <div class="cover-inner">
        <div class="cover-text">
          <div class="kicker light">${esc(META.event)}</div>
          <h1>${md(s.title)}</h1>
          <p class="lead light">${md(s.lead)}</p>
          <div class="cover-meta">${s.meta.map((m) => `<span>${md(m)}</span>`).join('')}</div>
        </div>
        <img class="cover-logo" src="logo.png" alt="Pramāṇa Bodhi logo" />
      </div>`
    case 'closing': return `
      <div class="cover-inner">
        <div class="cover-text">
          <h1>${md(s.title)}</h1>
          <p class="lead light">${md(s.lead)}</p>
          <div class="close-grid">${s.cards.map((c) => `<div><b>${md(c.title)}</b><p>${md(c.text)}</p></div>`).join('')}</div>
          <div class="cover-meta">${s.meta.map((m) => `<span>${md(m)}</span>`).join('')}</div>
        </div>
      </div>`
    case 'cards': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <div class="cards c${s.cols || s.cards.length}">${s.cards.map((c) => `
        <div class="card ${c.dark ? 'dark' : ''}">
          ${c.label ? `<div class="card-label">${md(c.label)}</div>` : ''}
          <h3>${md(c.title)} ${tag(c.tag)}</h3>
          ${blocks(c.blocks || (c.text ? [c.text] : []))}
        </div>`).join('')}</div>${s.foot ? `<div class="foot-note">${md(s.foot)}</div>` : ''}`
    case 'stats': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <div class="stats">${s.stats.map((x) => `<div class="stat"><div class="big">${md(x.value)}</div><div class="lbl">${md(x.label)}</div>${x.src ? `<div class="src">${md(x.src)}</div>` : ''}</div>`).join('')}</div>
      ${s.blocks ? `<div class="after-stats">${blocks(s.blocks)}</div>` : ''}`
    case 'table': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <table class="${s.compact ? 'compact' : ''}"><thead><tr>${s.columns.map((c) => `<th>${md(c)}</th>`).join('')}</tr></thead>
      <tbody>${s.rows.map((r) => `<tr>${r.map((c, i) => `<td${i === 0 ? ' class="first"' : ''}>${md(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>
      ${s.blocks ? `<div class="after-table">${blocks(s.blocks)}</div>` : ''}`
    case 'split': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <div class="split" style="grid-template-columns:${s.ratio || '1fr 1fr'}">
        <div class="col ${s.leftDark ? 'dark' : ''}">${s.leftTitle ? `<h3>${md(s.leftTitle)}</h3>` : ''}${blocks(s.left)}</div>
        <div class="col ${s.rightDark ? 'dark' : ''}">${s.rightTitle ? `<h3>${md(s.rightTitle)}</h3>` : ''}${blocks(s.right)}</div>
      </div>${s.foot ? `<div class="foot-note">${md(s.foot)}</div>` : ''}`
    case 'flow': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <ol class="flow f${s.steps.length}">${s.steps.map((x, i) => `<li><div class="step-n">${i + 1}</div><div class="step-who">${md(x.who || '')}</div><div class="step-say">${md(x.say)}</div><div class="step-what">${md(x.what)}</div></li>`).join('')}</ol>
      ${s.blocks ? `<div class="after-flow">${blocks(s.blocks)}</div>` : ''}`
    case 'layers': return `${s.lead ? `<p class="lead">${md(s.lead)}</p>` : ''}
      <div class="layers">${s.layers.map((L) => `<div class="layer ${L.kind || ''}"><div class="layer-name">${md(L.name)}</div><div class="layer-boxes">${L.boxes.map((b) => `<div class="box"><b>${md(b[0])}</b><span>${md(b[1] || '')}</span></div>`).join('')}</div></div>`).join('<div class="arrow" aria-hidden="true">▼</div>')}</div>
      ${s.blocks ? `<div class="after-flow">${blocks(s.blocks)}</div>` : ''}`
    default: return ''
  }
}

const css = fs.readFileSync(path.join(__dirname, 'deck.css'), 'utf8')
// Auto-fit: enlarge each slide's content (CSS zoom keeps it real text) until it would overflow, max 1.35x.
const fit = `(() => {
  const fits = (s) => {
    const c = s.querySelector('.content'); const f = s.querySelector('footer.sources'); const r = s.getBoundingClientRect()
    const limit = f ? f.getBoundingClientRect().top - 4 : r.bottom - 34
    let bottom = 0
    for (const k of c.querySelectorAll('*')) { const b = k.getBoundingClientRect(); if (b.height) bottom = Math.max(bottom, b.bottom); if (b.right > r.right - 30) return false }
    for (const k of c.querySelectorAll('.card, .col, .stat, .box, .flow li, td')) if (k.scrollHeight > k.clientHeight + 2) return false
    return bottom <= limit
  }
  for (const s of document.querySelectorAll('section.slide')) {
    if (s.classList.contains('dark-slide')) continue
    const c = s.querySelector('.content'); let z = 1
    c.style.zoom = 1
    while (z < 1.35) { c.style.zoom = (z + 0.025).toFixed(3); if (!fits(s)) { c.style.zoom = z.toFixed(3); break } z += 0.025 }
    s.dataset.zoom = c.style.zoom
  }
  document.body.dataset.fitted = '1'
})()`
const pages = SLIDES.map((s, i) => `
<section class="slide ${s.type === 'cover' || s.type === 'closing' ? 'dark-slide' : ''} type-${s.type}" aria-label="Slide ${i + 1}">
  ${s.type !== 'cover' && s.type !== 'closing' ? `<header><div class="kicker">${esc(s.kicker || '')}</div><h2>${md(s.title)}</h2></header>` : ''}
  <div class="content">${body(s)}</div>
  ${s.sources ? `<footer class="sources"><b>Sources:</b> ${md(s.sources)}</footer>` : ''}
  <div class="pageno">${i + 1} / ${SLIDES.length}${i ? ' · Pramāṇa Bodhi' : ''}</div>
</section>`).join('\n')

const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Pramāṇa Bodhi — Pitch Deck</title>
<meta name="author" content="Team Pramāṇa"><style>${css}</style></head><body>${pages}<script>${fit}</script></body></html>`
fs.writeFileSync(path.join(__dirname, 'deck.html'), html)
console.log(`wrote deck.html: ${SLIDES.length} slides`)
