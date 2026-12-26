// SMARTCARE's service worker. It lets Chrome and Edge install the website as an app, and when there is no
// internet it shows a short page with the emergency numbers instead of the browser's error page.
// It keeps no copy of the website itself, so every update of the website is seen at once.
const CACHE = "smartcare-offline-v2"; // a new name when offline.html changes, so the new page is kept
const OFFLINE_PAGE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(new Request(OFFLINE_PAGE, { cache: "reload" })))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => self.clients.claim())
  );
});

// Only page loads are handled; everything else (the server's answers, pictures, maps) goes on as usual.
self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE_PAGE)));
});
