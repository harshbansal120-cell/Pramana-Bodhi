// Demo Mode tours: the steps of the guided walkthrough. Every step is a real screen and a real feature.
//
// Step fields:
//   id, role ('student' | 'teacher' | 'parent': who is signed in), page (the app page id), target (CSS selector of the
//   element the popup points at; several, comma-separated, the first visible one wins; none = centred), title, body,
//   action: 'narrate' (play clip) | 'voice' (play scripted conversation turns [from, to]) | 'do' (a visitor action
//   performed for them, e.g. typing two names and pressing Enrol), after (shown once the action finished),
//   afterTarget (where the popup points once the action finished).
// Narration text comes from audio.json, so the popup and the voice always say the same thing.
import { CLIPS } from './audio.js'

const say = (id) => CLIPS[id]?.text || ''

// sets a React-controlled field and fires the input event, as typing would
function typeInto(el, value) {
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms))
const buttonWith = (text, root = document) => [...root.querySelectorAll('button')].find((b) => b.offsetParent && b.innerText.trim().includes(text))

export const SECTIONS = {
  student: { label: 'Student', who: 'Asha Verma, class 8' },
  teacher: { label: 'Teacher', who: 'Sunita Sharma, her maths teacher' },
  parent: { label: 'Parent', who: 'Meena Verma, her mother' },
}

export const STEPS = [
  { id: 'intro', section: 'intro', role: 'student', page: 'shome', title: 'Welcome to the Pramāṇa Bodhi demo', action: 'narrate', clip: 'n-intro',
    body: say('n-intro') },

  // ---------------------------------------------------------------- student
  { id: 's-home', section: 'student', role: 'student', page: 'shome', target: '.ask-card', title: 'Asha, a class 8 student', action: 'narrate', clip: 'n-student',
    body: say('n-student') },
  { id: 's-ask', section: 'student', role: 'student', page: 'guru', target: '.voice-dock .dock-orb', afterTarget: '.voice-dock', title: 'She asks by voice, in Hinglish',
    body: 'In the real app Asha taps the microphone and speaks. Here you hear a recording of her words, then Guru’s reply: the same reply the real engine gave.',
    action: 'voice', turns: [0, 1],
    after: 'Guru starts from the meaning (“per hundred”), then switches to a cricket example because she asked for one. Every reply ends with one question.' },
  { id: 's-mistake', section: 'student', role: 'student', page: 'guru', target: '.voice-dock .dock-orb', afterTarget: '.g-thinking, .voice-dock', title: 'A typical mistake',
    body: 'Asha answers with the percentage itself. Listen to what Guru does with it.', action: 'voice', turns: [2, 2],
    after: 'Guru suspects a known misconception, “treats the percentage as the amount”, but never labels anyone from one answer. It asks a question where her rule and the right rule give different answers. Its reasoning is shown under “How Guru read your answer”.' },
  { id: 's-fixed', section: 'student', role: 'student', page: 'guru', target: '.voice-dock .dock-orb', afterTarget: '.g-thinking, .voice-dock', title: 'The rule becomes visible',
    body: 'Asha works out the follow-up question, then a new cricket problem.', action: 'voice', turns: [3, 4],
    after: 'Two right answers in a row, so Guru tells her the mistake is fixed, in plain words, and moves on. Nothing about her was written as “wrong”.' },
  { id: 's-transfer', section: 'student', role: 'student', page: 'guru', target: '.voice-dock .dock-orb', afterTarget: '.voice-dock', title: 'Does it work somewhere new?',
    body: 'Guru checks the idea in a different setting (a shop discount), then asks Asha to explain it in her own words.', action: 'voice', turns: [5, 7],
    after: 'Understanding is checked by transfer and by explaining back, not only by right answers. Guru notices what her explanation left out.' },
  { id: 's-progress', section: 'student', role: 'student', page: 'journey', target: '.page.journey .grid, .page.journey', title: 'My progress',
    body: 'Asha’s progress page shows what she knows and what to revise, from her own answers. Her teacher and her mother see the same mastery numbers.' },

  // ---------------------------------------------------------------- teacher
  { id: 't-home', section: 'teacher', role: 'teacher', page: 'thome', target: '.class-cards, .page.teacher-home', title: 'Sunita, the teacher', action: 'narrate', clip: 'n-teacher',
    body: say('n-teacher') },
  { id: 't-ask', section: 'teacher', role: 'teacher', page: 'home', target: '.voice-dock .dock-orb', afterTarget: '.ct-insights, .page.classroom, .voice-dock', title: '“Kamzor bachche kaun hain?”',
    body: 'Sunita asks which children need help. The answer comes from the students’ recorded work, not from a guess.', action: 'voice', turns: [0, 0],
    after: 'It names the student, the evidence (Rohan missed two of the last seven school days) and a suggested next step, and opens My classes. It also says these are estimates for her to review.' },
  { id: 't-enrol', section: 'teacher', role: 'teacher', page: 'classroom', target: '[role=tablist], .page.classroom', afterTarget: '.ct-students, .page.classroom', title: 'Add two new students',
    body: 'Adding students takes one box: one “roll number, name” per line. We’ll add Nikhil Rao and Pooja Nair for you (only in this demo).', action: 'do',
    run: async () => {
      const tab = [...document.querySelectorAll('[role=tab]')].find((t) => /students/i.test(t.innerText))
      tab?.click()
      await wait(500)
      const box = document.querySelector('textarea[aria-label^="Students to add"]')
      if (!box) return false
      box.scrollIntoView({ block: 'center' })
      typeInto(box, '9, Nikhil Rao\n10, Pooja Nair')
      await wait(700)
      buttonWith('Enrol')?.click()
      await wait(1200)
      return true
    },
    after: 'Both appear in the class list, with no evidence about them yet. In the real app they can sign in straight away.' },
  { id: 't-homework', section: 'teacher', role: 'teacher', page: 'home', target: '.voice-dock .dock-orb', afterTarget: '.voice-dock', title: 'Homework by voice, sent only after “haan”',
    body: 'Sunita asks for percentage homework. Pramāṇa drafts it, reads it back and waits for a spoken yes.', action: 'voice', turns: [1, 2],
    after: 'Nothing that reaches students or parents goes out without a confirmation. (In the demo nothing is sent anywhere.)' },
  { id: 't-insights', section: 'teacher', role: 'teacher', page: 'teacher', target: '.page', title: 'Insights: who is struggling and why',
    body: 'The mastery map and misconceptions for the whole class: each insight says who, the evidence, and what to do next.' },

  // ---------------------------------------------------------------- parent
  { id: 'p-home', section: 'parent', role: 'parent', page: 'overview', target: '.page.parent-portal', title: 'Meena, Asha’s mother', action: 'narrate', clip: 'n-parent',
    body: say('n-parent') },
  { id: 'p-ask', section: 'parent', role: 'parent', page: 'home', target: '.voice-dock .dock-orb', afterTarget: '.voice-dock', title: '“Is hafte Asha ne kya seekha?”',
    body: 'Meena asks about Asha’s week, in Hinglish.', action: 'voice', turns: [0, 0],
    after: 'Plain words, no scores or jargon: what Asha worked on, what is going well, where she needs help, and one activity to do at home.' },
  { id: 'p-homelearn', section: 'parent', role: 'parent', page: 'homelearn', target: '.page.parent-portal', title: 'Home learning',
    body: 'Activities with things already at home (coins, rotis, a weighing scale). No phone or internet is needed for them.' },
  { id: 'p-message', section: 'parent', role: 'parent', page: 'home', target: '.voice-dock .dock-orb', afterTarget: '.voice-dock', title: 'A message to the teacher, by voice',
    body: 'Meena dictates a message. Pramāṇa reads it back and sends it only after she says “haan”.', action: 'voice', turns: [1, 2],
    after: 'The message is confirmed before it goes. Next, the Messages page.' },
  { id: 'p-messages', section: 'parent', role: 'parent', page: 'messages', target: '.page.parent-portal', title: 'Messages',
    body: 'Her message appears in the conversation with the teacher. (In the demo it stays in your browser.)' },

  { id: 'finale', section: 'finale', title: 'That’s the tour', action: 'narrate', clip: 'n-finale', body: say('n-finale'), summary: true },
]

/** The steps for one section only (a role's own short tour), with the intro and the finale. */
export function stepsFor(section) {
  if (!section || section === 'all') return STEPS
  return STEPS.filter((s) => s.section === section || s.id === 'finale')
}
