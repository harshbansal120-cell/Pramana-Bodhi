// Pramana offline service worker: keeps the app shell available without internet.
// Pages and built assets are cached on first load (network first, cache as fallback); API calls are never cached here,
// because lesson packs live in the page's own storage and answers are queued for sync (see src/offline/store.js).
const CACHE = 'pramana-shell-v3'   // v3: Pramāṇa Bodhi logo

self.addEventListener('install', (e) => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['/', '/index.html', '/logo.png', '/logo-mark.png', '/favicon.png']).catch(() => {}))) })
self.addEventListener('activate', (e) => { e.waitUntil(self.clients.claim()) })

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.origin !== location.origin) return
  // downloaded class media (audio, video, PDFs, compressed slide images): network first, the offline copy when it fails
  if (url.pathname.startsWith('/files/') || url.pathname === '/api/offline/image') {
    e.respondWith(fetch(e.request).catch(() => caches.open('pramana-media').then((c) => c.match(e.request.url)).then((r) => r || Response.error())))
    return
  }
  if (url.pathname.startsWith('/api/')) return
  e.respondWith(
    fetch(e.request).then((res) => {
      if (res.ok && (url.pathname === '/' || url.pathname.startsWith('/assets/') || url.pathname.endsWith('.html') || url.pathname.endsWith('.png'))) {
        const copy = res.clone()
        caches.open(CACHE).then((c) => c.put(e.request, copy))
      }
      return res
    }).catch(() => caches.match(e.request).then((r) => r || caches.match('/')))
  )
})
