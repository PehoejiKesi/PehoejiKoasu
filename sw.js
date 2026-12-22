/* ============================================================
   Pehoeji Koasu — Service Worker (Offline App Shell & Lyrics Cache)
   CACHE_VERSION is stamped automatically by .github/workflows/stamp-version.yml
   ============================================================ */
const CACHE_VERSION = 'v.20261221-214034';
const SHELL_CACHE = `pehoeji-shell-${CACHE_VERSION}`;
const RUNTIME_CACHE = `pehoeji-runtime-${CACHE_VERSION}`;
const FONT_CACHE = 'pehoeji-fonts-v1';

const APP_SHELL = [
  './',
  './index.html',
  './words.html',
  './editor.html',
  './site.webmanifest',
  './favicon.svg',
  './favicon.ico',
  './assets/favicon-32.png',
  './assets/icon-192.png',
  './assets/icon-512.png',
  './assets/icon-maskable-192.png',
  './assets/icon-maskable-512.png',
  './css/style.css',
  './i18n/en.js',
  './i18n/zh-TW.js',
  './i18n/poj.js',
  './js/i18n.js',
  './js/theme.js',
  './js/pwa.js',
  './js/fullscreen.js',
  './js/song-meta.js',
  './js/version.js',
  './js/songs-catalog.js',
  './js/karaoke-motion.js',
  './js/app.js',
  './js/words.js',
  './js/editor.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) =>
      Promise.allSettled(
        APP_SHELL.map((url) =>
          cache.add(new Request(url, { cache: 'reload' })).catch(() => {})
        )
      )
    )
  );
});

self.addEventListener('activate', (event) => {
  const keep = new Set([SHELL_CACHE, RUNTIME_CACHE, FONT_CACHE]);
  event.waitUntil(
    caches.keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith('pehoeji-') && !keep.has(k))
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function resolvePageFallback(pathname) {
  if (pathname.endsWith('/words') || pathname.endsWith('/words.html')) {
    return './words.html';
  }
  if (pathname.endsWith('/editor') || pathname.endsWith('/editor.html')) {
    return './editor.html';
  }
  return './index.html';
}

function isCacheableResponse(res) {
  return res && res.ok && (res.type === 'basic' || res.type === 'cors');
}

async function networkFirstNavigate(request, url) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const fresh = await fetch(request);
    if (isCacheableResponse(fresh)) {
      cache.put(resolvePageFallback(url.pathname), fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (_) {
    const fallbackPath = resolvePageFallback(url.pathname);
    return (
      (await cache.match(request, { ignoreSearch: true })) ||
      (await cache.match(fallbackPath)) ||
      (await cache.match('./index.html')) ||
      new Response('Offline — please reconnect to load Pehoeji Koasu.', {
        status: 503,
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
      })
    );
  }
}

async function staleWhileRevalidate(request, cacheName, fallbackIgnoreSearch) {
  const cache = await caches.open(cacheName);
  const exactHit = await cache.match(request);

  const networkPromise = fetch(request)
    .then((res) => {
      if (isCacheableResponse(res)) {
        cache.put(request, res.clone()).catch(() => {});
      }
      return res;
    })
    .catch(() => null);

  if (exactHit && request.cache !== 'no-cache') {
    return exactHit;
  }

  const networkRes = await networkPromise;
  if (networkRes) return networkRes;
  if (exactHit) return exactHit;

  if (fallbackIgnoreSearch) {
    const looseHit = await caches.match(request, { ignoreSearch: true });
    if (looseHit) return looseHit;
  }

  return new Response('', { status: 504, statusText: 'Offline' });
}

async function cacheFirstFont(request) {
  const cache = await caches.open(FONT_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  try {
    const fresh = await fetch(request);
    if (fresh && (fresh.ok || fresh.type === 'opaque')) {
      cache.put(request, fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (_) {
    return new Response('', { status: 504, statusText: 'Offline' });
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);

  // Google Fonts: cache font binaries long-term, SWR for CSS
  if (url.origin === 'https://fonts.gstatic.com') {
    event.respondWith(cacheFirstFont(request));
    return;
  }
  if (url.origin === 'https://fonts.googleapis.com') {
    event.respondWith(staleWhileRevalidate(request, FONT_CACHE, false));
    return;
  }

  // Only handle same-origin requests; leave YouTube / GitHub API untouched
  if (url.origin !== self.location.origin) return;

  // Never cache the service worker itself
  if (url.pathname.endsWith('/sw.js')) return;

  // HTML page navigations: network-first with offline app-shell fallback
  if (request.mode === 'navigate' || request.destination === 'document') {
    event.respondWith(networkFirstNavigate(request, url));
    return;
  }

  // Song lyrics, karaoke timings, and data indexes: stale-while-revalidate
  if (
    url.pathname.includes('/songs/') ||
    url.pathname.includes('/songs-syllables/') ||
    url.pathname.includes('/songs-words/') ||
    url.pathname.includes('/data/')
  ) {
    event.respondWith(staleWhileRevalidate(request, RUNTIME_CACHE, false));
    return;
  }

  // Static app assets (CSS, JS, i18n, icons, manifest)
  event.respondWith(staleWhileRevalidate(request, SHELL_CACHE, true));
});
