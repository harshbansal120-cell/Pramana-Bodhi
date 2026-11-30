// Accessibility safety net: every visible form field gets an accessible name. Explicit <label>/aria-label always wins;
// a field with neither is named by its placeholder (or title). The main forms carry real labels; this covers the rest.
export function labelUnnamedFields(root = document) {
  root.querySelectorAll('input, select, textarea').forEach((el) => {
    if (el.type === 'hidden' || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.labels?.length) return
    const name = el.placeholder || el.title || (el.type === 'file' ? 'Choose a file' : el.tagName === 'SELECT' ? 'Choose an option' : '')
    if (name) el.setAttribute('aria-label', name)
  })
}

export function watchFieldLabels() {
  if (typeof MutationObserver === 'undefined') return () => {}
  let t = null
  const run = () => { clearTimeout(t); t = setTimeout(() => labelUnnamedFields(), 120) }
  const mo = new MutationObserver(run)
  mo.observe(document.body, { childList: true, subtree: true })
  run()
  return () => mo.disconnect()
}

/** Esc closes the topmost dialog (it clicks the dialog's backdrop, or its Cancel / Close button). */
export function escapeClosesDialogs() {
  const onKey = (e) => {
    if (e.key !== 'Escape') return
    const layers = [...document.querySelectorAll('.modal-backdrop, .more-sheet')]
    const top = layers[layers.length - 1]
    if (!top) return
    const btn = [...top.querySelectorAll('button')].find((b) => /^(cancel|close)$/i.test(b.innerText.trim()))
    if (btn) btn.click(); else top.click()
  }
  document.addEventListener('keydown', onKey)
  return () => document.removeEventListener('keydown', onKey)
}
