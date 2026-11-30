// Editable PPTX from the same slides.js used for the PDF. Layout mirrors the HTML deck in simplified form.
const pptxgen = require('pptxgenjs')
const path = require('path')
const { SLIDES, META } = require('./slides.js')

const NAVY = '102A5C', GREEN = '22703A', GOLD = 'F2B134', INK = '16213A', MUTED = '4D576B', SOFT = 'F4F6FB', LINE = 'D9E0EC'
const TAGC = { Built: ['E6F4EA', GREEN], Partial: ['FDF3DC', '7A5300'], Planned: ['E9EEF8', '14306B'], Synthetic: ['FBEEE9', '8F3B22'], Illustrative: ['F0EDF8', '4B3B8F'] }
const W = 13.333, H = 7.5, MX = 0.6

const pres = new pptxgen()
pres.layout = 'LAYOUT_WIDE'
pres.title = 'Pramāṇa Bodhi — Pitch Deck'
pres.author = META.team
pres.company = 'Team Pramāṇa'
pres.theme = { headFontFace: 'Calibri', bodyFontFace: 'Calibri' }

pres.defineSlideMaster({ title: 'CONTENT', background: { color: 'FFFFFF' },
  objects: [{ text: { text: 'Pramāṇa Bodhi', options: { x: W - 3.1, y: H - 0.38, w: 2.0, h: 0.25, fontSize: 9, color: '7A8396', align: 'right' } } }],
  slideNumber: { x: W - 1.05, y: H - 0.38, w: 0.5, h: 0.25, fontSize: 9, color: '7A8396' } })
pres.defineSlideMaster({ title: 'DARK', background: { color: NAVY },
  slideNumber: { x: W - 1.05, y: H - 0.38, w: 0.5, h: 0.25, fontSize: 9, color: '9FB0D3' } })

// "**bold** and _italic_" -> pptxgenjs text runs
function runs(s, base = {}) {
  const out = []
  const re = /\*\*(.+?)\*\*|(^|[\s(])_(.+?)_(?=[\s.,;:)!?]|$)/g
  let last = 0, m
  const str = String(s ?? '')
  while ((m = re.exec(str))) {
    const pre = m[1] ? '' : m[2]
    if (m.index + pre.length > last) out.push({ text: str.slice(last, m.index + pre.length), options: { ...base } })
    out.push({ text: m[1] || m[3], options: { ...base, ...(m[1] ? { bold: true } : { italic: true }) } })
    last = re.lastIndex
  }
  if (last < str.length) out.push({ text: str.slice(last), options: { ...base } })
  return out
}
const para = (items) => items.flatMap((r, i) => (i < items.length - 1 ? [...r.slice(0, -1), { ...r[r.length - 1], options: { ...r[r.length - 1].options, breakLine: true } }] : r))

// blocks (strings, {title,text,tag}, {bullets}, {callout}, {quote}) -> runs for one text box
function blockRuns(list, { size = 12, color = INK, head = NAVY } = {}) {
  const parts = []
  for (const b of list || []) {
    if (typeof b === 'string') parts.push(runs(b, { fontSize: size, color, paraSpaceAfter: 4 }))
    else if (b.bullets) {
      if (b.title) parts.push(runs(b.title, { fontSize: size + 1, bold: true, color: head, paraSpaceAfter: 2 }))
      b.bullets.forEach((x) => parts.push(runs(x, { fontSize: size, color, bullet: true, paraSpaceAfter: 3 })))
    } else if (b.callout) parts.push(runs(b.callout, { fontSize: size, color: '5A4300', italic: false, paraSpaceAfter: 4 }))
    else if (b.quote) parts.push(runs(b.quote, { fontSize: size, color, italic: true }))
    else if (b.title) {
      parts.push(runs(b.title + (b.tag ? `  [${b.tag.toUpperCase()}]` : ''), { fontSize: size + 1, bold: true, color: head, paraSpaceAfter: 1 }))
      if (b.text) parts.push(runs(b.text, { fontSize: size, color, paraSpaceAfter: 5 }))
    }
  }
  return parts.length ? para(parts) : [{ text: '' }]
}

function header(slide, s) {
  slide.addText(s.kicker || '', { x: MX, y: 0.32, w: W - 2 * MX, h: 0.28, fontSize: 11, bold: true, color: GREEN, charSpacing: 1.5, margin: 0, isTextBox: true })
  slide.addText(s.title, { x: MX, y: 0.58, w: W - 2 * MX, h: 0.95, fontSize: 26, bold: true, color: NAVY, valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' })
}
function sources(slide, s) {
  if (s.sources) slide.addText(runs('**Sources:** ' + s.sources, { fontSize: 8.5, color: '5D6779' }), { x: MX, y: H - 0.72, w: W - 2 * MX - 1.4, h: 0.36, margin: 0, valign: 'top', isTextBox: true, fit: 'shrink' })
}
function lead(slide, s, y) {
  if (!s.lead) return y
  slide.addText(runs(s.lead, { fontSize: 13, color: MUTED }), { x: MX, y, w: W - 2 * MX, h: 0.5, margin: 0, valign: 'top', isTextBox: true, fit: 'shrink' })
  return y + 0.55
}
const box = (slide, x, y, w, h, dark) => slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: dark ? NAVY : SOFT }, line: { color: dark ? NAVY : LINE, width: 0.75 } })

function cards(slide, list, y0, cols, bottom) {
  const gap = 0.18, rows = Math.ceil(list.length / cols), cw = (W - 2 * MX - gap * (cols - 1)) / cols, ch = (bottom - y0 - gap * (rows - 1)) / rows
  list.forEach((c, i) => {
    const x = MX + (i % cols) * (cw + gap), y = y0 + Math.floor(i / cols) * (ch + gap)
    box(slide, x, y, cw, ch, c.dark)
    const parts = []
    if (c.label) parts.push(runs(c.label.toUpperCase(), { fontSize: 9.5, bold: true, color: c.dark ? GOLD : GREEN, paraSpaceAfter: 2 }))
    parts.push(runs(c.title + (c.tag ? `  [${c.tag.toUpperCase()}]` : ''), { fontSize: 14, bold: true, color: c.dark ? 'FFFFFF' : NAVY, paraSpaceAfter: 4 }))
    const body = blockRuns(c.blocks || (c.text ? [c.text] : []), { size: 11.5, color: c.dark ? 'E4E9F5' : INK, head: c.dark ? 'FFFFFF' : NAVY })
    slide.addText([...para(parts), { text: '', options: { breakLine: true } }, ...body], { x: x + 0.1, y: y + 0.08, w: cw - 0.2, h: ch - 0.16, valign: 'top', margin: 4, isTextBox: true, fit: 'shrink' })
  })
}
function twoBlocks(slide, list, y, h) {
  const half = (W - 2 * MX - 0.3) / 2
  ;(list || []).slice(0, 2).forEach((b, i) => slide.addText(blockRuns([b], { size: 11.5 }), { x: MX + i * (half + 0.3), y, w: half, h, valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' }))
}

SLIDES.forEach((s, idx) => {
  const dark = s.type === 'cover' || s.type === 'closing'
  const slide = pres.addSlide({ masterName: dark ? 'DARK' : 'CONTENT' })
  if (dark) {
    if (s.type === 'cover') {
      slide.addText(META.event.toUpperCase(), { x: 0.8, y: 1.35, w: 8, h: 0.3, fontSize: 12, bold: true, color: GOLD, margin: 0, isTextBox: true })
      slide.addText(s.title, { x: 0.8, y: 1.7, w: 7.9, h: 2.0, fontSize: 38, bold: true, color: 'FFFFFF', valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' })
      slide.addText(runs(s.lead, { fontSize: 15, color: 'DFE6F5' }), { x: 0.8, y: 3.75, w: 7.9, h: 1.3, valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' })
      slide.addText(s.meta.join('   ·   '), { x: 0.8, y: 5.3, w: 11, h: 0.4, fontSize: 12, color: 'FFFFFF', margin: 0, isTextBox: true })
      slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 9.2, y: 2.35, w: 3.4, h: 1.75, rectRadius: 0.15, fill: { color: 'FFFFFF' }, line: { color: 'FFFFFF' } })
      slide.addImage({ path: path.join(__dirname, 'logo.png'), x: 9.35, y: 2.5, w: 3.1, h: 1.45, sizing: { type: 'contain', w: 3.1, h: 1.45 }, altText: 'Pramāṇa Bodhi logo' })
    } else {
      slide.addText(s.title, { x: 0.8, y: 1.1, w: 11.7, h: 1.4, fontSize: 38, bold: true, color: 'FFFFFF', valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' })
      slide.addText(runs(s.lead, { fontSize: 15, color: 'DFE6F5' }), { x: 0.8, y: 2.55, w: 9, h: 1.1, valign: 'top', margin: 0, isTextBox: true, fit: 'shrink' })
      const cw = (11.73 - 0.4) / 3
      s.cards.forEach((c, i) => {
        slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.8 + i * (cw + 0.2), y: 3.9, w: cw, h: 1.5, rectRadius: 0.08, fill: { color: '1D3A72' }, line: { color: '3C5592', width: 0.75 } })
        slide.addText([{ text: c.title, options: { fontSize: 14, bold: true, color: GOLD, breakLine: true } }, { text: c.text, options: { fontSize: 12, color: 'E4E9F5' } }],
          { x: 0.9 + i * (cw + 0.2), y: 3.98, w: cw - 0.2, h: 1.36, valign: 'top', margin: 2, isTextBox: true, fit: 'shrink' })
      })
      slide.addText(s.meta.join('   ·   '), { x: 0.8, y: 5.75, w: 11, h: 0.4, fontSize: 12, color: 'FFFFFF', margin: 0, isTextBox: true })
    }
    return
  }
  header(slide, s)
  let y = lead(slide, s, 1.55)
  const bottom = s.sources ? H - 0.82 : H - 0.5
  if (s.type === 'cards') {
    const footH = s.foot ? 0.45 : 0
    cards(slide, s.cards, y, s.cols || s.cards.length, bottom - footH)
    if (s.foot) slide.addText(runs(s.foot, { fontSize: 11.5, color: MUTED }), { x: MX, y: bottom - 0.38, w: W - 2 * MX, h: 0.36, margin: 0, isTextBox: true, fit: 'shrink' })
  } else if (s.type === 'stats') {
    const gap = 0.18, cw = (W - 2 * MX - gap * 3) / 4
    s.stats.forEach((x, i) => {
      box(slide, MX + i * (cw + gap), y, cw, 1.45, true)
      slide.addText([{ text: x.value, options: { fontSize: 28, bold: true, color: GOLD, breakLine: true } }, ...runs(x.label, { fontSize: 11.5, color: 'FFFFFF' }).map((r, k, a) => (k === a.length - 1 ? { ...r, options: { ...r.options, breakLine: true } } : r)), { text: x.src || '', options: { fontSize: 8.5, color: 'B9C4DC' } }],
        { x: MX + i * (cw + gap) + 0.1, y: y + 0.06, w: cw - 0.2, h: 1.33, valign: 'top', margin: 3, isTextBox: true, fit: 'shrink' })
    })
    twoBlocks(slide, s.blocks, y + 1.62, bottom - y - 1.62)
  } else if (s.type === 'table') {
    const rows = [s.columns.map((c) => ({ text: c, options: { bold: true, color: 'FFFFFF', fill: { color: NAVY }, fontSize: 10 } })),
      ...s.rows.map((r, ri) => r.map((c, i) => ({ text: runs(c, { fontSize: s.compact ? 9.5 : 10.5, color: i === 0 ? NAVY : INK, bold: i === 0 }), options: { fill: { color: ri % 2 ? 'F7F9FC' : 'FFFFFF' } } })))]
    const tableH = Math.min(bottom - y - (s.blocks ? 1.25 : 0), 0.32 + s.rows.length * (s.compact ? 0.5 : 0.55))
    slide.addTable(rows, { x: MX, y, w: W - 2 * MX, fontFace: 'Calibri', border: { type: 'solid', color: LINE, pt: 0.5 }, valign: 'top', margin: 0.04, autoPage: false })
    if (s.blocks) twoBlocks(slide, s.blocks, y + tableH + 0.15, bottom - (y + tableH + 0.15))
  } else if (s.type === 'split') {
    const fr = (s.ratio || '1fr 1fr').split(' ').map(parseFloat), gap = 0.25, tw = W - 2 * MX - gap
    const lw = tw * fr[0] / (fr[0] + fr[1]), rw = tw - lw, h = bottom - y - (s.foot ? 0.45 : 0)
    ;[[s.left, s.leftTitle, s.leftDark, MX, lw], [s.right, s.rightTitle, s.rightDark, MX + lw + gap, rw]].forEach(([list, title, dk, x, w]) => {
      box(slide, x, y, w, h, dk)
      const parts = title ? [{ text: title, options: { fontSize: 15, bold: true, color: dk ? 'FFFFFF' : NAVY, breakLine: true, paraSpaceAfter: 4 } }] : []
      slide.addText([...parts, ...blockRuns(list, { size: 11.5, color: dk ? 'E4E9F5' : INK, head: dk ? 'FFFFFF' : NAVY })], { x: x + 0.12, y: y + 0.08, w: w - 0.24, h: h - 0.16, valign: 'top', margin: 4, isTextBox: true, fit: 'shrink' })
    })
    if (s.foot) slide.addText(runs(s.foot, { fontSize: 11.5, color: MUTED }), { x: MX, y: bottom - 0.38, w: W - 2 * MX, h: 0.36, margin: 0, isTextBox: true, fit: 'shrink' })
  } else if (s.type === 'flow') {
    const n = s.steps.length, gap = 0.14, cw = (W - 2 * MX - gap * (n - 1)) / n, ch = 2.55
    s.steps.forEach((st, i) => {
      const x = MX + i * (cw + gap)
      box(slide, x, y, cw, ch)
      slide.addShape(pres.shapes.OVAL, { x: x + 0.1, y: y + 0.1, w: 0.32, h: 0.32, fill: { color: GOLD }, line: { color: GOLD } })
      slide.addText(String(i + 1), { x: x + 0.1, y: y + 0.1, w: 0.32, h: 0.32, fontSize: 11, bold: true, color: NAVY, align: 'center', valign: 'middle', margin: 0, isTextBox: true })
      slide.addText([{ text: (st.who || '').toUpperCase(), options: { fontSize: 9.5, bold: true, color: GREEN, breakLine: true } }, ...runs(st.say, { fontSize: 11, italic: true, color: NAVY }).map((r, k, a) => (k === a.length - 1 ? { ...r, options: { ...r.options, breakLine: true } } : r)), ...runs(st.what, { fontSize: 10.5, color: INK })],
        { x: x + 0.08, y: y + 0.48, w: cw - 0.16, h: ch - 0.56, valign: 'top', margin: 2, isTextBox: true, fit: 'shrink' })
    })
    twoBlocks(slide, s.blocks, y + ch + 0.2, bottom - (y + ch + 0.2))
  } else if (s.type === 'layers') {
    const lh = 0.62, gap = 0.1
    s.layers.forEach((L, li) => {
      const ly = y + li * (lh + gap)
      slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: MX, y: ly, w: 1.6, h: lh, rectRadius: 0.06, fill: { color: L.kind === 'ours' ? GREEN : L.kind === 'ext' ? '5D6779' : NAVY }, line: { color: 'FFFFFF', width: 0 } })
      slide.addText(L.name, { x: MX + 0.05, y: ly, w: 1.5, h: lh, fontSize: 10.5, bold: true, color: 'FFFFFF', valign: 'middle', margin: 3, isTextBox: true, fit: 'shrink' })
      const bx0 = MX + 1.72, bw = (W - MX - bx0 - 0.08 * (L.boxes.length - 1)) / L.boxes.length
      L.boxes.forEach((b, bi) => {
        const bx = bx0 + bi * (bw + 0.08)
        slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: bx, y: ly, w: bw, h: lh, rectRadius: 0.06, fill: { color: L.kind === 'ext' ? 'F2F3F6' : SOFT }, line: { color: LINE, width: 0.75, dashType: L.kind === 'ext' ? 'dash' : 'solid' } })
        slide.addText([{ text: b[0], options: { fontSize: 10.5, bold: true, color: NAVY, breakLine: true } }, { text: b[1] || '', options: { fontSize: 9, color: MUTED } }], { x: bx + 0.05, y: ly + 0.02, w: bw - 0.1, h: lh - 0.04, valign: 'top', margin: 2, isTextBox: true, fit: 'shrink' })
      })
    })
    const after = y + s.layers.length * (lh + gap) + 0.1
    twoBlocks(slide, s.blocks, after, bottom - after)
  }
  sources(slide, s)
  slide.addNotes(`Slide ${idx + 1}: ${s.title}`)
})

pres.writeFile({ fileName: path.join(__dirname, 'Pramana_Bodhi_Pitch_Deck.pptx') }).then((f) => console.log('wrote', f))
