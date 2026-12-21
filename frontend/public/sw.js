/* Minimal Leafline PWA Service Worker
 * - Caches static app-shell assets only.
 * - Never intercepts or caches /api/, /health, non-GET, or cross-origin requests.
 */

const CACHE_NAME = "leafline-shell-v1.1.0";
const APP_SHELL_URLS = [
  "/",
  "/index.html",
  "/manifest.webmanifest",
  "/favicon.svg",
  "/icon-192.png",
  "/icon-512.png",
];

function isApiOrHealthPath(pathname) {
  return pathname === "/health" || pathname === "/api" || pathname.startsWith("/api/");
}

function isStaticAssetPath(pathname) {
  return (
    pathname.startsWith("/assets/") ||
    pathname === "/manifest.webmanifest" ||
    pathname === "/favicon.svg" ||
    pathname.endsWith(".png") ||
    pathname.endsWith(".svg") ||
    pathname.endsWith(".woff2") ||
    pathname.endsWith(".woff") ||
    pathname.endsWith(".css") ||
    pathname.endsWith(".js")
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL_URLS))
      .catch(() => undefined),
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith("leafline-shell-") && key !== CACHE_NAME)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Strictly network-only for API, auth, and health endpoints.
  if (isApiOrHealthPath(url.pathname) || url.pathname === "/sw.js") {
    return;
  }

  // Network-first for HTML navigations so deployments update immediately.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && response.type === "basic") {
            const copy = response.clone();
            event.waitUntil(
              caches
                .open(CACHE_NAME)
                .then((cache) => cache.put("/index.html", copy))
                .catch(() => undefined),
            );
          }
          return response;
        })
        .catch(() =>
          caches
            .match("/index.html")
            .then((cached) => cached || caches.match("/"))
            .then((fallback) => fallback || Response.error()),
        ),
    );
    return;
  }

  // Stale-while-revalidate for versioned static assets and icons.
  if (isStaticAssetPath(url.pathname)) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          const networkPromise = fetch(request)
            .then((response) => {
              if (response.ok && response.type === "basic") {
                const copy = response.clone();
                event.waitUntil(cache.put(request, copy).catch(() => undefined));
              }
              return response;
            })
            .catch(() => cached || Response.error());
          if (cached) {
            event.waitUntil(networkPromise.catch(() => undefined));
            return cached;
          }
          return networkPromise;
        }),
      ),
    );
  }
});
