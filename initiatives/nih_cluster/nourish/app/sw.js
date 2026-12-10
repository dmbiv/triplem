// Offline support: caches the app shell on install and serves it cache-first. The app never fetches data
// from anywhere, so the cache is all it needs. Bump VERSION whenever a file changes.
const VERSION = 'tracetable-0.1.0-r4';
const SHELL = [
  './',
  './index.html',
  './styles.css',
  './fonts/atkinson-hyperlegible-latin-400-normal.woff2',
  './fonts/atkinson-hyperlegible-latin-700-normal.woff2',
  './fonts/atkinson-hyperlegible-mono-latin-400-normal.woff2',
  './fonts/atkinson-hyperlegible-mono-latin-700-normal.woff2',
  './manifest.webmanifest',
  './icons/icon.svg',
  './icons/icon-180.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './js/main.js',
  './js/conditions.js',
  './js/dates.js',
  './js/demo.js',
  './js/engagement.js',
  './js/experiment.js',
  './js/foods.js',
  './js/nutrition.js',
  './js/patterns.js',
  './js/report.js',
  './js/stats.js',
  './js/store.js',
  './js/tagger.js',
  './js/ui.js',
  './js/version.js',
  './js/views/checkin.js',
  './js/views/experiments.js',
  './js/views/insights.js',
  './js/views/meal.js',
  './js/views/onboarding.js',
  './js/views/report.js',
  './js/views/settings.js',
  './js/views/today.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  event.respondWith(caches.match(event.request, { ignoreSearch: true }).then((hit) => hit || fetch(event.request)));
});
