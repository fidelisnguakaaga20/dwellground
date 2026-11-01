/* DWELLGROUND: network-only. No CacheStorage, IndexedDB or queued mutations. */
self.addEventListener("install", () => { self.skipWaiting(); });
self.addEventListener("activate", (event) => { event.waitUntil(self.clients.claim()); });
self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || request.mode !== "navigate" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith(fetch(request, { cache: "no-store" }).catch(() => new Response(
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>DWELLGROUND — offline</title><body style="margin:0;background:#f8f7f3;color:#064e3b;font:18px system-ui"><main style="max-width:32rem;margin:15vh auto;padding:1.5rem"><h1>You’re offline</h1><p>Reconnect to use DWELLGROUND. Account details and property information need a live connection.</p><p>If this is the local preview, keep the laptop running and reconnect to it.</p><a href="/">Try again</a></main></body></html>',
    { status: 503, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" } },
  )));
});
