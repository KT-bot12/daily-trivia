const CACHE_NAME = 'daily-trivia-v3.1.0';
// 每日收錄的新知庫放在 auto-data 分支，也要能離線讀取
const AUTO_DATA_URL = 'https://raw.githubusercontent.com/KT-bot12/daily-trivia/auto-data/facts-auto.json';
const CORE_ASSETS = [
  './',
  './index.html',
  './facts.json',
  './facts-auto.json',
  './manifest.json',
  './assets/icon-192.png',
  './assets/icon-512.png',
  './assets/vendor/tailwind.css',
  './assets/vendor/lucide.min.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // 只快取同網域的檔案（含 assets/vendor 的樣式與圖示）與新知庫資料，維基百科等外部 API 直接連線
  if (url.origin === self.location.origin || url.origin + url.pathname === AUTO_DATA_URL) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.status === 200) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
          }
          return res;
        })
        .catch(() =>
          caches.match(req, { ignoreSearch: true }).then((cached) => {
            if (cached) return cached;
            if (req.mode === 'navigate') return caches.match('./index.html');
            return Response.error();
          })
        )
    );
  }
});
