// Demo Mode scenario engine: deterministic replies for the voice conversations.
//
// Each role has one recorded conversation (data.json "conversations", captured from the real agent by
// scripts/build_demo_data.py). The engine keeps a position per role:
//   - the visitor's words (spoken by the tour, or typed) that match the next line, or any later line, play that turn;
//   - anything else gets an honest "this demo follows a script" reply naming what to say next. Nothing is invented.
// Replies carry the ids of their prerecorded clips (audio.json): demo_audio (the reply) and demo_user_audio.

export const ROLES = ['student', 'teacher', 'parent']

export const normalize = (s) => String(s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '')
  .replace(/[^a-z0-9ऀ-ॿ]+/g, ' ').trim()

export function createScenario(conversations) {
  const pos = { student: 0, teacher: 0, parent: 0 }
  const turnsOf = (role) => conversations?.[role]?.turns || []
  const lineFor = (role, i) => {
    const t = turnsOf(role)[i]
    return t ? { index: i, text: t.user, clip: `${role[0]}-u${i}`, replyClip: `${role[0]}-a${i}` } : null
  }
  const reply = (role, i) => {
    const t = turnsOf(role)[i]
    pos[role] = i + 1
    return { ...t.res, demo_audio: `${role[0]}-a${i}`, demo_user_audio: `${role[0]}-u${i}`, demo_turn: i, demo_total: turnsOf(role).length }
  }
  return {
    /** The next scripted line for this role (what the visitor "says" when they tap the mic), or null at the end. */
    next: (role) => lineFor(role, pos[role]),
    position: (role) => pos[role],
    total: (role) => turnsOf(role).length,
    /** The agent's reply to something said in the demo. */
    respond(role, text) {
      const turns = turnsOf(role)
      const said = normalize(text)
      for (let i = pos[role]; i < turns.length; i++) {
        if (normalize(turns[i].user) === said) return reply(role, i)
      }
      const nxt = lineFor(role, pos[role])
      const lang = role === 'student' ? 'hinglish' : 'en'
      const say = nxt
        ? `This demo follows a short script, so I can only answer its questions here. Tap the microphone to hear the next one, or type: “${nxt.text}”.`
        : 'That is the end of this conversation in the demo. Use “Replay” or “Restart” in the tour to hear it again.'
      return { say, lang, demo_hint: true, demo_audio: null }
    },
    /** Rewind one role (replay) or every role (restart / reset). */
    reset(role) { if (role) pos[role] = 0; else ROLES.forEach((r) => { pos[r] = 0 }) },
    /** Put a role at a given turn (the tour jumping back to a step). */
    seek(role, i) { pos[role] = Math.max(0, Math.min(i, turnsOf(role).length)) },
  }
}
