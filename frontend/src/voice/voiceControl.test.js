// Voice lifecycle rules (barge-in, echo, interruption) and voice clicks that need a yes. Runs with `npm test` (jsdom).
import { beforeEach, describe, expect, it } from 'vitest'
import { browserText, domCommand, isEcho, isInterrupt, sentences, shouldBargeIn } from './voiceControl.js'

const SAID = ['Chalo fractions samjhte hain. Teen chauthai ka matlab hai chaar mein se teen hisse.', null,
  'चलो फ्रैक्शन्स समझते हैं। तीन चौथाई का मतलब है चार में से तीन हिस्से।']

describe('echo detection across scripts', () => {
  it("recognises Guru's own Hinglish coming back in Devanagari or Roman", () => {
    expect(isEcho('तीन चौथाई का मतलब है', ...SAID)).toBe(true)
    expect(isEcho('teen chauthai ka matlab', ...SAID)).toBe(true)
  })
  it('does not treat a new sentence as echo', () => {
    expect(isEcho('mujhe percentages padhne hain abhi', ...SAID)).toBe(false)
  })
  it('handles empty input', () => {
    expect(isEcho('', ...SAID)).toBe(false)
    expect(isEcho('hello')).toBe(false)
  })
})

describe('barge-in: what is allowed to cut Guru off', () => {
  it('interrupt words always stop Guru, in several languages', () => {
    for (const w of ['stop', 'ruko', 'रुको', 'wait', 'ek minute', 'बस']) expect(isInterrupt(w)).toBe(true)
    for (const w of ['stop', 'ruko', 'रुको']) expect(shouldBargeIn(w, ...SAID)).toBe(true)
  })
  it('a real sentence that is not echo stops Guru', () => {
    expect(shouldBargeIn('mujhe percentages padhne hain abhi', ...SAID)).toBe(true)
  })
  it('short sounds, fillers and echo never stop Guru', () => {
    for (const w of ['hmm', 'ok', 'teen', 'haan']) expect(shouldBargeIn(w, ...SAID)).toBe(false)
    expect(shouldBargeIn('तीन चौथाई का मतलब है चार में से', ...SAID)).toBe(false)
  })
})

describe('speech text', () => {
  it('a Hindi browser voice gets the Devanagari reading; other voices the original', () => {
    const res = { say: 'Shabaash', speak: 'Shabaash', speak_deva: 'शाबाश' }
    expect(browserText(res, 'hi-IN')).toBe('शाबाश')
    expect(browserText(res, 'en-IN')).toBe('Shabaash')
  })
  it('long replies are split into sentence chunks (Chrome cuts long utterances off)', () => {
    const parts = sentences('This is the first sentence of a fairly long reply. Here is a second one that adds more detail. And a third.')
    expect(parts.length).toBeGreaterThan(1)
    expect(parts.join(' ')).toContain('third')
  })
})

describe('voice clicks on buttons with consequences need a yes', () => {
  let clicks
  beforeEach(() => {
    clicks = []
    document.body.innerHTML = '<button id="pub">Publish to class</button><button id="show">Show report</button>'
    document.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => clicks.push(b.id)))
    // jsdom has no layout: report a size so the buttons count as visible
    Element.prototype.getBoundingClientRect = () => ({ width: 80, height: 30, top: 0, left: 0, right: 80, bottom: 30 })
    Element.prototype.scrollIntoView = () => {}
  })
  it('an ordinary button is pressed at once', () => {
    expect(domCommand('click show report')).toEqual({ say: '' })
    expect(clicks).toEqual(['show'])
  })
  it('Publish is only pressed after "haan"', () => {
    const ask = domCommand('click publish to class')
    expect(ask.say).toMatch(/Say yes or no/)
    expect(clicks).toEqual([])
    expect(domCommand('haan')).toEqual({ say: '' })
    expect(clicks).toEqual(['pub'])
  })
  it('"no" cancels, and nothing is pressed', () => {
    domCommand('click publish to class')
    expect(domCommand('nahi').say).toMatch(/not pressed/)
    expect(clicks).toEqual([])
    expect(domCommand('haan')).toBeNull()            // the earlier question no longer applies
  })
})
