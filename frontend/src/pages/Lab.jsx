import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { api, pct } from '../api.js'
import { Tabs } from '../components/ui.jsx'
import { DebatePanel, ExperimentPanel, RadarCheck, TransferPanel, WorkingPanel } from './LabTools.jsx'

// Mind Lab: how the student thinks, remembers and transfers, all inferred from what they did.
// Learning DNA, Forgetting Radar, Transfer, Cognitive Twin, Explain-my-mistake, language, and the tools.

const STYLE_COLORS = { visual: '#22c55e', analogy: '#f59e0b', procedural: '#3b82f6', socratic: '#a855f7', real_world: '#06b6d4' }
const STATE_COLORS = { understood: '#22c55e', partial: '#f59e0b', not_understood: '#ef4444', untested: '#475569' }
const TOPIC_RING = { Fractions: ['#3b82f6', '★'], Percentages: ['#d946ef', '◆'], 'Linear equations': ['#facc15', '◆'], Foundations: ['#22c55e', '●'] }

function Card({ title, extra, children, className = '' }) {
  return (
    <section className={`lab-card ${className}`}>
      <header><h3>{title}</h3>{extra}</header>
      {children}
    </section>
  )
}

function Gauge({ value, label }) {
  const v = value == null ? null : Math.max(0, Math.min(1, value))
  const R = 80, cx = 110, cy = 100
  const ang = (t) => Math.PI * (0.75 + 1.5 * t)
  const pt = (t, r = R) => [cx + r * Math.cos(ang(t)), cy + r * Math.sin(ang(t))]
  const arc = (a, b) => { const [x1, y1] = pt(a), [x2, y2] = pt(b); return `M${x1},${y1} A${R},${R} 0 ${b - a > 0.66 ? 1 : 0} 1 ${x2},${y2}` }
  return (
    <svg viewBox="0 0 220 190" className="lab-gauge" role="img" aria-label={`Calibration ${v == null ? 'unknown' : Math.round(v * 100)}`}>
      <defs><linearGradient id="gg" x1="0" x2="1"><stop offset="0" stopColor="#ef4444" /><stop offset="0.5" stopColor="#facc15" /><stop offset="1" stopColor="#22c55e" /></linearGradient></defs>
      <path d={arc(0, 1)} className="lab-gauge-track" />
      <path d={arc(0, 1)} stroke="url(#gg)" className="lab-gauge-fill" />
      {v != null && <circle cx={pt(v)[0]} cy={pt(v)[1]} r={7} className="lab-gauge-knob" />}
      <text x={cx} y={cy + 6} textAnchor="middle" className="lab-big">{v == null ? '–' : Math.round(v * 100)}</text>
      <text x={cx} y={cy + 30} textAnchor="middle" className="lab-gauge-label">{label}</text>
    </svg>
  )
}

function AreaChart({ series, threshold, color = '#34d399', height = 120 }) {
  const W = 300, H = height
  if (!series.length) return <p className="lab-muted">Curves appear once you've learned something.</p>
  const n = series[0].curve.length
  const x = (i) => (i / (n - 1)) * W
  const y = (v) => H - 6 - v * (H - 12)
  const id = `g${color.slice(1)}`
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="lab-area" role="img" aria-label="Predicted recall over the next 30 days">
      <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".55" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
      {threshold != null && <line x1={0} x2={W} y1={y(threshold)} y2={y(threshold)} className="lab-threshold" />}
      {series.map((s, k) => {
        const pts = s.curve.map((v, i) => `${x(i)},${y(v)}`).join(' ')
        return (
          <g key={s.concept_id} opacity={k === 0 ? 1 : 0.45}>
            {k === 0 && <polygon points={`0,${H} ${pts} ${W},${H}`} fill={`url(#${id})`} />}
            <polyline points={pts} fill="none" stroke={color} strokeWidth={k === 0 ? 2.2 : 1.2} />
          </g>
        )
      })}
      <text x={4} y={y(threshold) - 4} className="lab-axis">retention line</text>
      <text x={W - 4} y={H - 2} textAnchor="end" className="lab-axis">+30 days</text>
    </svg>
  )
}

function Ring({ value, color, icon, label, sub }) {
  const R = 38, C = 2 * Math.PI * R
  return (
    <div className="lab-ring">
      <svg viewBox="0 0 100 100" role="img" aria-label={`${label} transfer ${value == null ? 'untested' : Math.round(value * 100) + '%'}`}>
        <circle cx={50} cy={50} r={R} className="lab-ring-track" />
        <circle cx={50} cy={50} r={R} stroke={color} className="lab-ring-fill" strokeDasharray={`${(value || 0) * C} ${C}`} transform="rotate(-90 50 50)" />
        <text x={50} y={44} textAnchor="middle" fill={color} fontSize="14">{icon}</text>
        <text x={50} y={62} textAnchor="middle" className="lab-ring-num">{value == null ? '–' : `${Math.round(value * 100)}%`}</text>
      </svg>
      <b>{label}</b><small>{sub}</small>
    </div>
  )
}

function Spider({ axes }) {
  const cx = 150, cy = 140, R = 100, n = axes.length
  const pt = (i, r) => [cx + r * Math.sin((2 * Math.PI * i) / n), cy - r * Math.cos((2 * Math.PI * i) / n)]
  const poly = (vals) => vals.map((v, i) => pt(i, R * v).join(',')).join(' ')
  return (
    <svg viewBox="0 0 300 290" className="lab-spider" role="img" aria-label="Learning DNA radar chart">
      {[0.25, 0.5, 0.75, 1].map((r) => <polygon key={r} points={poly(axes.map(() => r))} className="lab-spider-web" />)}
      {axes.map((a, i) => <line key={a.label} x1={cx} y1={cy} x2={pt(i, R)[0]} y2={pt(i, R)[1]} className="lab-spider-web" />)}
      <polygon points={poly(axes.map((a) => a.base ?? 0.5))} className="lab-spider-b" />
      <polygon points={poly(axes.map((a) => a.value))} className="lab-spider-a" />
      {axes.map((a, i) => <circle key={i} cx={pt(i, R * a.value)[0]} cy={pt(i, R * a.value)[1]} r={3.5} className="lab-spider-dot" />)}
      {axes.map((a, i) => {
        const [x, y] = pt(i, R + 22)
        return <text key={a.label} x={x} y={y} textAnchor="middle" className="lab-axis">{a.label}</text>
      })}
    </svg>
  )
}

function TwinMap({ twin, selected, onSelect }) {
  const cols = {}
  twin.nodes.forEach((n) => (cols[n.depth] ||= []).push(n))
  const pos = {}
  Object.entries(cols).forEach(([d, ns]) => ns.forEach((n, i) => { pos[n.id] = [20 + d * 150, 20 + i * 56] }))
  const W = 20 + Object.keys(cols).length * 150, H = 20 + Math.max(...Object.values(cols).map((c) => c.length)) * 56
  return (
    <div className="lab-twin-scroll">
      <svg width={W} height={H} role="img" aria-label="Cognitive twin: concept states and prerequisites">
        {twin.edges.map((e) => {
          const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to]
          return <path key={e.from + e.to} d={`M${x1 + 126},${y1 + 20} C${x1 + 140},${y1 + 20} ${x2 - 14},${y2 + 20} ${x2},${y2 + 20}`}
            className={`lab-edge ${e.weak ? 'weak' : ''}`} />
        })}
        {twin.nodes.map((n) => (
          <g key={n.id} transform={`translate(${pos[n.id][0]},${pos[n.id][1]})`} onClick={() => onSelect(n.id)} className={`lab-node ${selected === n.id ? 'sel' : ''}`}>
            <rect width={126} height={40} rx={9} stroke={STATE_COLORS[n.state]} />
            <circle cx={12} cy={20} r={5} fill={STATE_COLORS[n.state]} />
            <text x={22} y={17} className="lab-node-t">{n.name.length > 18 ? n.name.slice(0, 17) + '…' : n.name}</text>
            <text x={22} y={31} className="lab-node-s">{n.attempts ? pct(n.mastery) : 'untested'}{n.misconceptions.length ? ' · ⚠' : ''}</text>
            <title>{`${n.name}: ${n.state.replace('_', ' ')}`}</title>
          </g>
        ))}
      </svg>
    </div>
  )
}

const TOOLS = [
  ['debate', '🗣', 'Socratic Debate', 'Defend your answer; build a counterexample'],
  ['working', '✍', 'Show your working', 'Draw, photo or type: Guru checks every step'],
  ['experiment', '🧪', 'Visual experiments', 'Fraction bars, balance, dice, angles'],
  ['transfer', '🔁', 'Transfer test', 'Same idea, a setting you have never seen'],
]

export default function Lab({ student, setPage, labFocus, clearLabFocus }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [tool, setTool] = useState(null)
  const [section, setSection] = useState('me')   // Mind Lab sections (tabs)
  const [why, setWhy] = useState(null)
  const [sel, setSel] = useState(null)
  const [check, setCheck] = useState(null)
  const [expInit, setExpInit] = useState(null)
  const [langBusy, setLangBusy] = useState(false)
  const [langMsg, setLangMsg] = useState(null)
  const [gloss, setGloss] = useState([])

  const load = useCallback(() => api.get(`/api/guru/students/${student.id}/lab`).then(setD).catch((e) => setErr(e.message)), [student.id])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (labFocus?.experiment) { setTool('experiment'); setSection('tools'); setExpInit(labFocus.experiment); clearLabFocus?.() }
    else if (labFocus?.tool) { setTool(labFocus.tool); setSection('tools'); clearLabFocus?.() }
  }, [labFocus])  // eslint-disable-line react-hooks/exhaustive-deps
  const lang = d?.session?.display_lang || (student.language === 'en' ? 'en' : 'hinglish')
  useEffect(() => {
    const code = ['en', 'hinglish'].includes(lang) ? 'hi' : lang
    api.get(`/api/guru/glossary?lang=${code}${d?.session?.concept ? `&concept=${d.session.concept}` : ''}`).then(setGloss).catch(() => {})
  }, [lang, d?.session?.concept])

  const askWhy = async (c) => { setSel(c); setWhy(await api.get(`/api/guru/students/${student.id}/twin/why/${c}`)) }
  const retry = async (mid) => { await api.post(`/api/guru/students/${student.id}/mistakes/${mid}/retry`); setPage('guru') }
  const setLang = async (display, terms) => {
    setLangBusy(true)
    try { const r = await api.post(`/api/guru/students/${student.id}/language`, { display, terms }); setLangMsg(r); load() } catch (e) { setErr(e.message) }
    setLangBusy(false)
  }

  const spiderAxes = useMemo(() => {
    if (!d) return []
    const s = Object.fromEntries(d.dna.reasoning_style.scores.map((x) => [x.modality, x.score]))
    const tr = d.transfer.filter((x) => x.transfer != null)
    const ret = d.dna.retention.mean_half_life_days
    const deb = Object.values(d.debates).filter((x) => x.rate != null)
    return [
      { label: 'Visual', value: s.visual }, { label: 'Procedural', value: s.procedural }, { label: 'Verbal', value: s.verbal },
      { label: 'Examples', value: s.example }, { label: 'Calibration', value: d.dna.calibration.score ?? 0.5 },
      { label: 'Retention', value: ret ? Math.min(1, ret / 60) : 0.3 },
      { label: 'Transfer', value: tr.length ? tr.reduce((a, x) => a + x.transfer, 0) / tr.length : 0.3 },
      { label: 'Defends ideas', value: deb.length ? deb.reduce((a, x) => a + x.rate, 0) / deb.length : 0.3 },
    ].map((a) => ({ ...a, base: 0.5 }))
  }, [d])

  if (err && !d) return <div className="lab"><p className="lab-note bad">{err}</p></div>
  if (!d) return <div className="lab"><p className="lab-muted">Loading your Mind Lab…</p></div>

  const { dna, radar, twin } = d
  const resp = dna.learning_response.filter((r) => r.trials > 0)
  const totalTrials = resp.reduce((a, r) => a + r.trials, 0)
  const topics = ['Fractions', 'Percentages', 'Linear equations'].map((topic) => {
    const rows = d.transfer.filter((x) => x.topic === topic)
    const tested = rows.filter((x) => x.transfer != null)
    return { topic, transfer: tested.length ? tested.reduce((a, x) => a + x.transfer, 0) / tested.length : null,
      mastery: rows.length ? rows.reduce((a, x) => a + x.mastery, 0) / rows.length : null, bound: rows.some((x) => x.status === 'context-bound') }
  })
  const due = radar.due
  const nextFade = radar.items.find((r) => r.status !== 'not_learned')
  const transferable = d.transfer.length ? d.transfer : twin.nodes.filter((n) => n.attempts).map((n) => ({ concept_id: n.id, name: n.name }))

  const SECTIONS = [['me', 'How I learn'], ['tools', 'Try it yourself'], ['twin', 'Why am I stuck?'], ['mistakes', 'My mistakes', d.mistakes.length || null], ['language', 'Language']]
  const openTool = (k) => { setTool(k); setSection('tools') }

  return (
    <div className="lab">
      <header className="lab-head">
        <h1 className="lab-title">Mind Lab</h1>
        <p className="lab-sub">How you think, remember and use what you learn. Guru works this out from your own answers ({dna.answers} so far), not from a quiz about yourself.</p>
      </header>
      <Tabs tabs={SECTIONS} value={section} onChange={setSection} label="Mind Lab sections" />

      {section === 'me' && (
        <div className="lab-grid">
          <Card title="Do you know when you're unsure?">
            <Gauge value={dna.calibration.score} label={dna.calibration.score == null ? 'need 4+ answers' : dna.calibration.label.split(':')[0]} />
            <p className="lab-muted small center">{dna.calibration.score == null ? 'Answer a few questions and say how sure you are to find out.'
              : `${dna.calibration.wrong_while_confident} wrong answer(s) given with confidence.`}</p>
          </Card>

          <Card title="What you may forget soon" extra={due.length > 0 && <span className="lab-badge warn">{due.length} due</span>}>
            <div className="lab-big-line">{nextFade ? (nextFade.days_to_threshold <= 0 ? 'Due now' : `${Math.round(nextFade.days_to_threshold)} days`) : '–'}
              <small>{nextFade ? `until ${nextFade.name.toLowerCase()} fades` : 'nothing learned yet'}</small></div>
            <AreaChart series={radar.items.filter((r) => r.status !== 'not_learned').slice(0, 4)} threshold={radar.threshold} />
            {due.slice(0, 3).map((r) => (
              <div key={r.concept_id} className="lab-due">
                <span className="grow">{r.name}<small> · recall {pct(r.recall)} · learned {Math.round(r.days_since)}d ago</small></span>
                <button className="lab-btn small" onClick={() => setCheck(r.concept_id)}>Quick check</button>
              </div>
            ))}
          </Card>

          <Card title="What helps you learn" extra={<span className="lab-badge">{dna.reasoning_style.evidence} trials</span>}>
            <small className="lab-muted">You learn best from</small>
            <div className="lab-big-word">{dna.reasoning_style.inferred_label || 'Still finding out'}</div>
            <div className="lab-stack" aria-label="Share of teaching trials by explanation style">
              {resp.length ? resp.map((r) => <i key={r.style} style={{ width: `${(r.trials / totalTrials) * 100}%`, background: STYLE_COLORS[r.style] }} title={r.label} />)
                : <i style={{ width: '100%', background: '#1e293b' }} />}
            </div>
            {dna.learning_response.map((r) => (
              <div key={r.style} className="lab-legend">
                <i style={{ background: STYLE_COLORS[r.style] }} /><span className="grow">{r.label}</span>
                <small>{r.trials ? `${r.successes}/${r.trials} next-item · lift ${r.lift >= 0 ? '+' : ''}${Math.round(r.lift * 100)}` : 'not tried'}</small>
              </div>
            ))}
          </Card>

          <Card title="Using ideas in new places" extra={<button className="lab-pill" onClick={() => openTool('transfer')}>Test me</button>}>
            <div className="lab-rings">
              {topics.map((t) => <Ring key={t.topic} value={t.transfer} color={TOPIC_RING[t.topic][0]} icon={TOPIC_RING[t.topic][1]} label={t.topic}
                sub={t.mastery == null ? 'not started' : `mastery ${pct(t.mastery)}${t.bound ? ' · context-bound' : ''}`} />)}
            </div>
            <p className="lab-muted small">Right answers in settings where you did not learn the idea.</p>
          </Card>

          <Card title="Mistakes you tend to make">
            {dna.error_tendencies.filter((t) => t.count > 0).length === 0 && <p className="lab-muted">No pattern yet.</p>}
            {dna.error_tendencies.filter((t) => t.count > 0).slice(0, 5).map((t) => (
              <div key={t.id} className="lab-tend">
                <div className="row"><span className="grow">{t.label}</span><b>{t.count}</b></div>
                <div className="lab-bar"><i style={{ width: `${Math.min(100, t.rate * 300)}%` }} /></div>
                {t.examples[0] && <small className="lab-muted">“{t.examples[0].said}”</small>}
              </div>
            ))}
            {dna.retention.fastest_fading && <p className="lab-muted small">Fades fastest: {dna.retention.fastest_fading.name} (half-life ~{dna.retention.fastest_fading.half_life_days} days)</p>}
          </Card>

          <Card title="Your learning profile">
            <Spider axes={spiderAxes} />
            {dna.insights.map((s, i) => <p key={i} className="lab-muted small">• {s}</p>)}
          </Card>
        </div>
      )}

      {section === 'tools' && (<>
        <div className="lab-tools">
          {TOOLS.map(([k, icon, t, sub]) => (
            <button key={k} className={`lab-tool ${tool === k ? 'on' : ''}`} aria-pressed={tool === k} onClick={() => setTool(tool === k ? null : k)}>
              <span className="lab-tool-icon" aria-hidden="true">{icon}</span><b>{t}</b><small>{sub}</small>
            </button>
          ))}
        </div>
        {!tool && <p className="lab-muted">Choose a tool to start.</p>}
        {tool && (
          <section className="lab-card lab-panel">
            <header><h3>{TOOLS.find((x) => x[0] === tool)[2]}</h3><button className="lab-pill" onClick={() => setTool(null)}>Close</button></header>
            {tool === 'debate' && <DebatePanel student={student} claims={d.claims} onDone={load} />}
            {tool === 'working' && <WorkingPanel student={student} onDone={load} />}
            {tool === 'experiment' && <ExperimentPanel student={student} types={d.experiment_types} initial={expInit} onDone={load} />}
            {tool === 'transfer' && <TransferPanel student={student} concepts={transferable.length ? transferable : [{ concept_id: 'm-pct', name: 'Percentage of a quantity' }]} onDone={load} />}
          </section>
        )}
      </>)}

      {section === 'twin' && (
        <Card title="Why am I stuck?" extra={<span className="lab-muted small">choose a topic to see the reason</span>}>
          <div className="lab-legend-row">{Object.entries(STATE_COLORS).map(([k, c]) => <span key={k}><i style={{ background: c }} />{k.replace('_', ' ')} ({twin.counts[k]})</span>)}</div>
          <TwinMap twin={twin} selected={sel} onSelect={askWhy} />
          {why && (
            <div className="lab-why">
              <p><b>{why.summary}</b></p>
              <div className="lab-path">{why.path.map((s, i) => (
                <div key={s.concept_id} className="lab-path-step">
                  <div className="row"><span className="lab-dot" style={{ background: STATE_COLORS[s.state] }} /><b className="grow">{i ? '↳ ' : ''}{s.name}</b><small>{s.attempts ? pct(s.mastery) : 'untested'}</small></div>
                  {s.misconceptions.map((m) => <small key={m.id} className="lab-muted">⚠ {m.name} ({m.status}){m.said[0] && <>: <q>{m.said[0]}</q></>}</small>)}
                  {s.responses.slice(-2).map((r, k) => <small key={k} className="lab-muted">Q: {r.question} · you said <q>{r.said}</q></small>)}
                </div>
              ))}</div>
              <small className="lab-muted">{why.note}</small>
            </div>
          )}
          {twin.predictions.length > 0 && (<>
            <h4>Topics that may be hard next</h4>
            {twin.predictions.slice(0, 3).map((p) => <p key={p.concept_id} className="lab-muted small">• {p.name}: about {pct(p.predicted_success)} expected success, because {p.reason}.</p>)}
          </>)}
        </Card>
      )}

      {section === 'mistakes' && (
        <Card title="Explain my mistake" extra={<span className="lab-badge">private to you</span>}>
          {d.mistakes.length === 0 && <p className="lab-muted">No mistake pattern yet. When Guru notices one, its story appears here.</p>}
          <div className="lab-timeline">
            {d.mistakes.slice(0, 6).map((m) => (
              <div key={m.misconception_id} className={`lab-tl stage-${m.stage.replace(/ /g, '-')}`}>
                <div className="row"><b className="grow">{m.name}</b><span className="lab-badge">{m.stage}</span></div>
                <small className="lab-muted">{m.concept} · {Math.round(m.days_ago)} days ago</small>
                <p className="small"><b>You believed:</b> {m.belief}</p>
                {m.revealed_by.said && <p className="small"><b>Noticed when you said:</b> <q>{m.revealed_by.said}</q>{m.revealed_by.question && <span className="lab-muted"> (to “{m.revealed_by.question.slice(0, 80)}”)</span>}</p>}
                <p className="small"><b>Guru:</b> {m.challenged.how}.</p>
                <p className="small">{m.corrected ? '✓ Corrected' : '… not yet corrected'} · {m.independent ? '✓ you use it on your own' : `${m.since.correct}/${m.since.answers} right since`}</p>
                <button className="lab-btn small" onClick={() => retry(m.misconception_id)}>Let's see how I solve it now</button>
              </div>
            ))}
          </div>
        </Card>
      )}

      {section === 'language' && (
        <Card title="Language">
          <p className="lab-muted small">Switch any time: the lesson, its question and its answer stay exactly the same.</p>
          <div className="row wrap">{Object.entries(d.languages).map(([k, l]) => (
            <button key={k} className={`pill ${lang === k ? 'on' : ''}`} aria-pressed={lang === k} disabled={langBusy} onClick={() => setLang(k, d.session?.terms || 'en')}>{l}</button>
          ))}</div>
          <label className="lab-check"><input type="checkbox" checked={(d.session?.terms || 'en') === 'en'} onChange={(e) => setLang(lang, e.target.checked ? 'en' : 'native')} />
            keep maths terms in English</label>
          {langMsg && <p className="lab-note small">{langMsg.say}{langMsg.translation && !langMsg.translation.translated && <><br /><small className="lab-muted">{langMsg.translation.reason}</small></>}</p>}
          {(d.session?.lang_trail || []).length > 0 && <small className="lab-muted">Trail: {d.session.lang_trail.map((t) => d.languages[t.lang]).join(' → ')} · concept kept throughout</small>}
          <h4>Glossary</h4>
          <div className="lab-gloss">{gloss.slice(0, 10).map((g) => <span key={g.en}><b>{g.en}</b> {g.native}<small> · {g.hinglish}</small></span>)}</div>
        </Card>
      )}

      {check && <RadarCheck student={student} concept={check} onClose={(changed) => { setCheck(null); if (changed) load() }} />}
    </div>
  )
}
