const library = "papers-magazines";
const issue = /^(\/\d{4}-\d{2}-\d{2})(?:\/index\.html|\/)?$/;
const asset = /^\/(?:press|figures)\/[\w.-]+$/;

self.addEventListener("install", (event) => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

async function read(request, path) {
  const cache = await caches.open(library);
  if (asset.test(path)) {
    const cached = await cache.match(request);
    if (cached) return cached;
  }
  try {
    return await fetch(request);
  } catch (error) {
    const dates = (await cache.keys()).map((key) => new URL(key.url).pathname).filter((p) => issue.test(p)).sort();
    if (path === "/api/dates") return Response.json({ dates: dates.map((p) => p.slice(1)), counts: {} });
    if (path === "/" && dates.length) return Response.redirect(new URL(dates.at(-1), self.location.origin));
    const day = issue.exec(path)?.[1];
    const saved = day && await cache.match(day);
    if (saved) return saved;
    throw error;
  }
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  const path = url.pathname;
  if (asset.test(path) || issue.test(path) || path === "/" || path === "/api/dates") event.respondWith(read(event.request, path));
});
