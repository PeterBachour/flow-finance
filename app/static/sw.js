const VERSION='7.0.0-rc.1';
const CACHE=`flow-v${VERSION}`;
const SHELL=[
  '/', '/?source=pwa', '/legacy/', '/static/v7-lab.js?v=7.0.0-rc.1',
  '/manifest.webmanifest?v=7.0.0-rc.1',
  '/static/app.css?v=7.0.0-rc.1',
  '/static/v4-ui.js?v=7.0.0-rc.1',
  '/static/financial-intelligence.css?v=7.0.0-rc.1',
  '/static/financial-intelligence-ui.js?v=7.0.0-rc.1',
  '/static/financial-integrity.css?v=7.0.0-rc.1',
  '/static/financial-integrity-ui.js?v=7.0.0-rc.1',
  '/static/decision-budget.css?v=7.0.0-rc.1',
  '/static/decision-budget-ui.js?v=7.0.0-rc.1',
  '/static/month-insights.css?v=7.0.0-rc.1',
  '/static/month-insights-ui.js?v=7.0.0-rc.1',
  '/static/manual-review.css?v=7.0.0-rc.1',
  '/static/manual-review-ui.js?v=7.0.0-rc.1',
  '/static/commitment-engine.css?v=7.0.0-rc.1',
  '/static/commitment-engine-ui.js?v=7.0.0-rc.1',
  '/static/screen-integrity.css?v=7.0.0-rc.1',
  '/static/screen-integrity-ui.js?v=7.0.0-rc.1',
  '/static/financial-visualization.css?v=7.0.0-rc.1',
  '/static/financial-visualization-ui.js?v=7.0.0-rc.1',
  '/static/movement-wealth.css?v=7.0.0-rc.1',
  '/static/movement-wealth-ui.js?v=7.0.0-rc.1',
  '/static/pre-v5-settings-ui.js?v=7.0.0-rc.1',
  '/static/advanced-analysis.css?v=7.0.0-rc.1',
  '/static/advanced-analysis-ui.js?v=7.0.0-rc.1',
  '/static/v48-operations.css?v=7.0.0-rc.1',
  '/static/v48-operations-ui.js?v=7.0.0-rc.1',
  '/static/month-consolidation.css?v=7.0.0-rc.1',
  '/static/month-consolidation-ui.js?v=7.0.0-rc.1',
  '/static/wealth-readiness.css?v=7.0.0-rc.1',
  '/static/wealth-readiness-ui.js?v=7.0.0-rc.1',
  '/static/pre-v5-freeze.css?v=7.0.0-rc.1',
  '/static/pre-v5-freeze-ui.js?v=7.0.0-rc.1',
  '/static/v5-home-ui.js?v=7.0.0-rc.1',
  '/static/v5-planning.css?v=7.0.0-rc.1',
  '/static/v5-planning-ui.js?v=7.0.0-rc.1',
  '/static/v5-recommendations-ui.js?v=7.0.0-rc.1',
  '/static/v5-predictive.css?v=7.0.0-rc.1',
  '/static/v5-predictive-ui.js?v=7.0.0-rc.1',
  '/static/v51-events.css?v=7.0.0-rc.1',
  '/static/v51-events-ui.js?v=7.0.0-rc.1',
  '/static/v51-scenarios.css?v=7.0.0-rc.1',
  '/static/v51-scenarios-ui.js?v=7.0.0-rc.1',
  '/static/v55-history.css?v=7.0.0-rc.1',
  '/static/v55-history-ui.js?v=7.0.0-rc.1',
  '/static/v57-data-quality.css?v=7.0.0-rc.1',
  '/static/v57-data-quality-ui.js?v=7.0.0-rc.1',
  '/static/changelog.json',
  '/static/icon-192.png?v=7.0.0-rc.1',
  '/static/icon-512.png?v=7.0.0-rc.1',
  '/static/icon-maskable-512.png?v=7.0.0-rc.1',
  '/static/apple-touch-icon.png?v=7.0.0-rc.1'
];
self.addEventListener('install',event=>{event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting()))});
self.addEventListener('activate',event=>{event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>/^flow-v\d+\./.test(key)&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim()))});
// Only installed assets can be read offline. Never store runtime responses.
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || request.method !== 'GET') return;
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(fetch(event.request,{cache:'no-store'}));
    return;
  }
  const key = url.pathname + url.search;
  if (!SHELL.includes(key)) return;
  event.respondWith(fetch(request, {cache:'no-store'}).catch(async () =>
    (await (await caches.open(CACHE)).match(key)) || Response.error()));
});
