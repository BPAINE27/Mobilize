// Mobilize service worker: caches the app's own files so it opens fast and shows a clear message offline.
// It never caches API data or pages, because those are live and per-person.
const CACHE = 'mobilize-v1';
const ASSETS = ['/static/app.css', '/static/common.js', '/static/pm.js', '/static/driver.js', '/static/dispatch.js',
                '/static/icons/icon-192.png', '/manifest.webmanifest'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; })
                  .catch(() => caches.match(e.request)));
    return;
  }
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(() => new Response(
      '<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><body style="font:18px system-ui;padding:32px;text-align:center">' +
      '<h2>You\'re offline</h2><p>Mobilize needs a connection to show live requests and runs. Reconnect and reload.</p>',
      {headers: {'Content-Type': 'text/html'}, status: 503})));
  }
});
