/* PoE2 AI service worker: makes the site installable and lets the app shell open offline.
 *
 * Market data is never served from cache: /api/* and data/*.json always go to the network, so the
 * app can't show old prices as if they were current (offline, it says it can't load data instead).
 * - page loads: network first, falling back to the last cached page when offline
 * - hashed build files (assets/*) and icons: cache first (their names change with every build)
 */
const CACHE = 'poe2ai-shell-v1'
const scope = new URL(self.registration.scope)

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(['./', 'manifest.webmanifest', 'icon-192.png'].map(p => new URL(p, scope).href))).catch(() => {}))
  self.skipWaiting()
})

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()))
})

self.addEventListener('fetch', e => {
  const req = e.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== scope.origin) return                                   // currency icons etc.: browser default
  const path = url.pathname.slice(scope.pathname.length)
  if (path.startsWith('api/') || path.startsWith('data/')) return            // live data: network only

  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(scope.href, copy)) }
      return res
    }).catch(() => caches.match(scope.href).then(r => r || Response.error())))
    return
  }
  if (path.startsWith('assets/') || /\.(png|svg|webmanifest)$/.test(path)) {
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)) }
      return res
    })))
  }
})
