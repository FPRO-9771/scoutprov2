// ScoutPro's service worker: keeps the app usable when the signal is slow or gone.
// Rendered by Flask (/sw.js) so it knows the current fingerprinted asset URLs.
//
//   Static files   kept on the phone; never fetched twice.
//   Pages          asked for from the network first. If that takes longer than
//                  PATIENCE and the phone has a saved copy, the saved copy is
//                  shown (marked, so the page can say how old it is) while the
//                  fresh one finishes downloading for next time.
//   No saved copy and no signal: the /offline page.
//
// Saving scouting reports is not done here: see static/js/outbox.js.

const ASSETS = {{ assets|tojson }};
const STATIC_CACHE = 'static-{{ version }}';
const PAGE_CACHE = 'pages';
const OFFLINE_PAGE = '/offline';
const PATIENCE = 3000;      // ms to wait for the network before showing a saved copy

// Pages that change who or where the scout is: never saved, and they make every
// saved page out of date
const SESSION_PAGES = ['/login', '/logout', '/switch-team', '/events'];
// Pages that should always be live
const LIVE_ONLY = ['/admin', '/offline', '/sw.js'];

const startsWithAny = (path, prefixes) => prefixes.some(p => path === p || path.startsWith(p + '/'));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(STATIC_CACHE)
            .then(cache => cache.addAll([...ASSETS, OFFLINE_PAGE]))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys()
            .then(names => Promise.all(names
                .filter(name => name.startsWith('static-') && name !== STATIC_CACHE)
                .map(name => caches.delete(name))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', event => {
    const request = event.request;
    const url = new URL(request.url);
    if (request.method !== 'GET' || url.origin !== self.location.origin) return;

    if (url.pathname.startsWith('/static/')) {
        event.respondWith(staticFile(request));
    } else if (request.mode === 'navigate') {
        event.respondWith(page(event, url));
    }
});

async function staticFile(request) {
    const cached = await caches.match(request);
    if (cached) return cached;
    const response = await fetch(request);
    if (response.ok && new URL(request.url).searchParams.has('v')) {
        const cache = await caches.open(STATIC_CACHE);
        cache.put(request, response.clone());
    }
    return response;
}

async function page(event, url) {
    const request = event.request;
    if (startsWithAny(url.pathname, SESSION_PAGES)) {
        await caches.delete(PAGE_CACHE);
        return fetch(request).catch(offlinePage);
    }
    if (startsWithAny(url.pathname, LIVE_ONLY)) {
        return fetch(request).catch(offlinePage);
    }

    const cache = await caches.open(PAGE_CACHE);
    const saved = await cache.match(request);
    const fresh = fetch(request).then(async response => {
        // A redirect means this wasn't the page asked for (e.g. sent to sign in)
        if (response.ok && !response.redirected) {
            await cache.put(request, await stamped(response.clone()));
        }
        return response;
    });

    if (!saved) return fresh.catch(offlinePage);

    const first = await Promise.race([fresh.catch(() => null), sleep(PATIENCE).then(() => null)]);
    if (first) return first;
    event.waitUntil(fresh.catch(() => {}));     // let it finish for next time
    return savedCopy(saved);
}

// Remember when a page was saved, so a saved copy can say how old it is
async function stamped(response) {
    const headers = new Headers(response.headers);
    headers.set('X-Saved-At', String(Date.now()));
    return new Response(await response.blob(), { status: response.status, headers });
}

// static/js/app.js reads data-saved-at and tells the scout
async function savedCopy(saved) {
    const html = (await saved.text()).replace('<body', `<body data-saved-at="${saved.headers.get('X-Saved-At')}"`);
    return new Response(html, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

async function offlinePage() {
    return (await caches.match(OFFLINE_PAGE)) || Response.error();
}
