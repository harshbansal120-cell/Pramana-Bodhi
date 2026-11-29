// Offline Mode storage: lesson packs and the queue of answers waiting to sync. Everything lives in localStorage,
// keyed per student, so a shared device keeps every student's offline work separate.
import { api } from '../api.js'

const PACK = (sid) => `pramana.pack.${sid}`
const QUEUE = 'pramana.offline.queue'

export async function downloadPack(studentId, classId = null) {
  const q = classId ? `class_id=${classId}` : `student_id=${studentId}`
  const pack = await api.get(`/api/offline/pack?${q}`)
  const ids = classId ? pack.roster.map((r) => r.id) : [studentId]
  for (const id of ids) localStorage.setItem(PACK(id), JSON.stringify({ ...pack, student_id: id }))
  localStorage.setItem('pramana.pack.roster', JSON.stringify(pack.roster || []))     // for switching students while offline
  return { concepts: pack.concepts.length, students: ids.length, size: Math.round(JSON.stringify(pack).length / 1024), firstId: ids[0] }
}

/** Keep the class's audio, video, PDFs and (compressed) slide images in the browser cache for offline use. */
export async function cacheMedia(media, maxBytes = 150 * 1024 * 1024) {
  if (!('caches' in window) || !media?.length) return { files: 0, kb: 0 }
  const cache = await caches.open('pramana-media')
  let files = 0, bytes = 0
  for (const m of media) {
    if (m.bytes && bytes + m.bytes > maxBytes) continue
    try {
      const res = await fetch(m.url)
      if (!res.ok) continue
      const blob = await res.clone().blob()
      await cache.put(m.url, res)
      files += 1; bytes += blob.size
    } catch { /* skip this file */ }
  }
  return { files, kb: Math.round(bytes / 1024) }
}

export function offlineRoster() { try { return JSON.parse(localStorage.getItem('pramana.pack.roster') || '[]') } catch { return [] } }

export function getPack(studentId) {
  try { return JSON.parse(localStorage.getItem(PACK(studentId)) || 'null') } catch { return null }
}

export function queue() {
  try { return JSON.parse(localStorage.getItem(QUEUE) || '[]') } catch { return [] }
}

export function enqueue(item) {
  const q = queue()
  q.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, ts: Date.now() / 1000, ...item })
  localStorage.setItem(QUEUE, JSON.stringify(q.slice(-2000)))
}

export async function syncNow() {
  const q = queue()
  if (!q.length || !navigator.onLine) return { synced: 0, pending: q.length }
  const r = await api.post('/api/offline/sync', { responses: q })
  localStorage.setItem(QUEUE, JSON.stringify([]))           // the server dedupes by id, so a retry is always safe
  return { ...r, pending: 0 }
}

// ---- answer checking without the server: digits, "3/4", "3 by 4", decimals and common Hindi / English number words
const WORDS = { zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  fifteen: 15, twenty: 20, thirty: 30, forty: 40, fifty: 50, hundred: 100, ek: 1, do: 2, teen: 3, char: 4, chaar: 4, paanch: 5, panch: 5,
  chhe: 6, saat: 7, aath: 8, nau: 9, das: 10, bees: 20, pachaas: 50, sau: 100, half: 0.5, aadha: 0.5 }

export function parseAnswer(text) {
  const t = (text || '').toLowerCase().replace(/[०-९]/g, (d) => '०१२३४५६७८९'.indexOf(d))
  const frac = t.match(/(-?\d+)\s*(?:\/|by|bata|over|upon)\s*(\d+)/)
  if (frac) return { n: +frac[1], d: +frac[2] }
  const num = t.match(/-?\d+(?:\.\d+)?/)
  if (num) {
    const v = num[0]
    if (v.includes('.')) { const dp = v.split('.')[1].length; return { n: Math.round(+v * 10 ** dp), d: 10 ** dp } }
    return { n: +v, d: 1 }
  }
  const words = t.split(/\s+/).map((w) => WORDS[w]).filter((x) => x !== undefined)
  if (words.length >= 3 && /by|bata/.test(t)) return { n: words[0], d: words[words.length - 1] }
  if (words.length) return words[0] === 0.5 ? { n: 1, d: 2 } : { n: words[0], d: 1 }
  return null
}

function asFrac(s) { const [n, d] = String(s).split('/'); return { n: +n, d: d ? +d : 1 } }
export function same(a, b) { return a && b && a.n * b.d === b.n * a.d }

/** Check one answer against a pack problem: {correct, misconception?, remedy?, solution}. */
export function check(item, text) {
  const v = parseAnswer(text)
  if (!v) return { unreadable: true }
  if (same(v, asFrac(item.key))) return { correct: true, solution: item.solution }
  for (const [val, info] of Object.entries(item.bugs || {})) {
    if (same(v, asFrac(val))) return { correct: false, misconception: info.name, remedy: info.remedy, solution: item.solution }
  }
  return { correct: false, solution: item.solution }
}
