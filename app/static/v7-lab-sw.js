/* Only the V7 lab shell. Never cache requests containing financial data. */
const CACHE = "flow-v7-lab-shell-5";
const SHELL = ["/v7/", "/static/v7-lab.js", "/v7/manifest.webmanifest"];
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL))));
self.addEventListener("activate", event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k=>k.startsWith("flow-v7-lab-shell-")&&k!==CACHE).map(k=>caches.delete(k)))) ));
self.addEventListener("fetch", event => {
  const request = event.request, url = new URL(request.url);
  // All API requests remain network-only, including GETs and errors.
  if(request.method!=="GET" || url.origin!==self.location.origin || url.search || !SHELL.includes(url.pathname))return;
  event.respondWith(fetch(request).catch(async()=>await caches.match(request)||Response.error()));
});
