// UX refinement: navigation integrity (voice can always reach a page), shared components, accessibility helpers.
import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { describe, expect, it } from 'vitest'
import { NAV, PAGE_VIEW, VIEW_PAGE } from './App.jsx'
import { Metric, ProgressChip, Tabs, niceDate } from './components/ui.jsx'
import { labelUnnamedFields } from './a11y.js'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

function render(el) {
  const div = document.createElement('div')
  document.body.appendChild(div)
  const root = createRoot(div)
  act(() => root.render(el))
  return { div, root }
}

describe('navigation', () => {
  it('every page the voice can open is in that role\'s menu', () => {
    for (const role of ['student', 'teacher', 'parent']) {
      const ids = new Set(NAV[role].map((n) => n[0]))
      for (const [view, page] of Object.entries(VIEW_PAGE[role])) expect(ids.has(page), `${role}: ${view} -> ${page}`).toBe(true)
    }
  })
  it('each role has a short everyday menu (≤ 5 items) and nothing was dropped', () => {
    for (const role of ['student', 'teacher', 'parent']) {
      const main = NAV[role].filter((n) => n[4] === 'main')
      expect(main.length).toBeLessThanOrEqual(5)
      expect(new Set(NAV[role].map((n) => n[0])).size).toBe(NAV[role].length)          // no duplicates
      for (const n of NAV[role]) { expect(n[1]).toBeTruthy(); expect(n[2]).toBeTruthy(); expect(['main', 'more']).toContain(n[4]) }
    }
    // pages that existed before the redesign are all still reachable
    const all = new Set(Object.values(NAV).flat().map((n) => n[0]))
    for (const old of ['guru', 'today', 'journey', 'lab', 'dashboard', 'speaking', 'modes', 'practice', 'tutor', 'home', 'classroom', 'copilot',
      'voices', 'teacher', 'classmode', 'library', 'evaluation', 'overview', 'pjourney', 'attendance', 'homelearn', 'messages', 'achievements', 'report', 'settings']) {
      expect(all.has(old), old).toBe(true)
    }
  })
  it('the new home pages map to a view the brain knows', () => {
    expect(PAGE_VIEW.shome).toBe('home')
    expect(PAGE_VIEW.thome).toBe('home')
    expect(NAV.student[0][0]).toBe('shome')
    expect(NAV.teacher[0][0]).toBe('thome')
    expect(NAV.parent[0][0]).toBe('overview')
  })
})

describe('shared components', () => {
  it('dates read like people say them', () => {
    expect(niceDate('2026-12-10')).toMatch(/10 Dec/)
    expect(niceDate('')).toBe('')
    expect(niceDate('not a date')).toBe('not a date')
  })
  it('a status chip carries words and an icon, not colour alone', () => {
    const { div } = render(<ProgressChip kind="try">2 to revise</ProgressChip>)
    expect(div.textContent).toContain('2 to revise')
    expect(div.querySelector('svg')).not.toBeNull()
  })
  it('a metric with no data shows a dash and a reason, never a misleading 0', () => {
    const { div } = render(<Metric value={null} label="homework handed in" explain="no homework given yet" />)
    expect(div.textContent).toContain('—')
    expect(div.textContent).toContain('no homework given yet')
  })
  it('tabs: selected state is exposed and arrow keys move between tabs', () => {
    let value = 'a'
    const onChange = (v) => { value = v }
    const { div } = render(<Tabs label="Sections" value="a" onChange={onChange} tabs={[['a', 'Students'], ['b', 'Attendance']]} />)
    const tabs = div.querySelectorAll('[role=tab]')
    expect(tabs[0].getAttribute('aria-selected')).toBe('true')
    act(() => { tabs[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })) })
    expect(value).toBe('b')
  })
})

describe('accessibility helpers', () => {
  it('unnamed fields get a name from their placeholder; real labels are left alone', () => {
    document.body.innerHTML = '<input id="a" placeholder="Title"><label for="b">Name</label><input id="b" placeholder="x"><select id="c"></select>'
    labelUnnamedFields()
    expect(document.getElementById('a').getAttribute('aria-label')).toBe('Title')
    expect(document.getElementById('b').getAttribute('aria-label')).toBeNull()
    expect(document.getElementById('c').getAttribute('aria-label')).toBe('Choose an option')
  })
})
