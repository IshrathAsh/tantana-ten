// Offline support only: no push, no badges, no background sync.
const SHELL = "tantana-shell-v18";
const FILES = ["./", "index.html", "manifest.json", "logo.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png", "paper-grain.png", "paper-stain.png",
  "fonts/old-standard-tt-latin-400-italic.woff2", "fonts/old-standard-tt-latin-400-normal.woff2", "fonts/old-standard-tt-latin-700-normal.woff2"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(FILES)));
  self.skipWaiting();
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL && k !== "ten-data").map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.endsWith("data.json")) {
    // fresh news first, last copy if offline
    e.respondWith(fetch(e.request).then(r => {
      const copy = r.clone(); caches.open("ten-data").then(c => c.put(e.request, copy)); return r;
    }).catch(() => caches.match(e.request)));
  } else {
    e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
  }
});
