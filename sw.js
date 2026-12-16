// 렛츠헤어 서비스 워커 — /hair/ 스코프. 화면은 네트워크 우선(최신), 끊기면 저장본.
// 이전에는 "구버전 정리용" no-op 워커였다(2026-12-17 실제 셸 캐시 워커로 교체).
// 캐시 삭제는 자기 접두사(lets-hair-)만 — github.io 한 출처에 다른 서비스 캐시가 함께 있다.
const CACHE = 'lets-hair-shell-v1';
const PREFIX = 'lets-hair-';
const CORE = ['./', './favicon/manifest.json', './favicon/android-icon-192x192.png', './favicon/512x512.png', './og-1200x630.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE)
    .then(c => Promise.allSettled(CORE.map(u => c.add(u))))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => k.startsWith(PREFIX) && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === 'navigate') {
    e.respondWith(
      fetch(req)
        .then(r => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(req, copy)); } return r; })
        .catch(() => caches.match(req).then(r => r || caches.match('./')))
    );
    return;
  }

  if (/\.(?:css|js|mjs|png|jpe?g|svg|webp|woff2?)$/.test(url.pathname)) {
    e.respondWith(
      caches.match(req).then(hit => {
        const net = fetch(req).then(r => {
          if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }
          return r;
        });
        return hit || net;
      })
    );
  }
});
