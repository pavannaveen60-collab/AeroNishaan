// Network-first document navigation. No storage of images, reports, credentials,
// API results, map tiles or other potentially private content.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate" ||
      new URL(request.url).origin !== self.location.origin) return;
  event.respondWith(fetch(request).catch(() => new Response(
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AeroNishaan offline</title><body style="font:16px system-ui;margin:32px;color:#263b30"><h1>AeroNishaan is offline</h1><p>Connect to the internet and try again. No reports or readings are available offline.</p><a href="/">Try again</a></body></html>',
    {status:503, headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"}}
  )));
});
