// ScoutPro's service worker: keeps the app usable when the signal is slow or gone.
// Rendered by Flask (/sw.js) so it knows the current fingerprinted asset URLs.
//
//   Static files   kept on the phone; never fetched twice.
//   Pages          asked for from the network first. If that takes longer than
//                  PATIENCE and the phone has a saved copy, the saved copy is
//                  shown (marked, so the page can say how old it is) while the
//                  fresh one finishes downloading; the page then swaps to it,
//                  so a list of who is scouted catches up even on a slow signal.
//   The match form one page for every robot (its address says which), so one
//                  copy is kept and shown at once; it is refreshed for next time.
//   No saved copy and no signal: the /offline page, which links to the scouting lists.
//
// A page can also ask for others to be kept before they are needed
// (<body data-keep-pages>, sent from static/js/app.js): the match list and the
// forms, so a scout can pick and scout any match or robot with no signal, and
// Home, so the app still opens.
//
// Saving scouting reports is not done here: see static/js/outbox.js.

const ASSETS = {{ assets|tojson }};
const STATIC_CACHE = 'static-{{ version }}';
const PAGE_CACHE = 'pages';
const OFFLINE_PAGE = '/offline';
const HOME = '/home';
const PATIENCE = 3000;      // ms to wait for the network before showing a saved copy
const KEEP_FRESH = 5 * 60 * 1000;   // ms before a page kept ahead of time is fetched again

// Pages that change who or where the scout is: never saved, and they make every
// saved page out of date
const SESSION_PAGES = ['/login', '/logout', '/switch-team', '/events'];
// Pages that should always be live
const LIVE_ONLY = ['/admin', '/offline', '/sw.js'];
// Pages that are the same whatever follows the "?" in their address
const ANY_ROBOT_PAGES = ['/scout/match-form', '/scout/robot-form'];
// Pages just downloaded behind a saved copy: the next request for one is answered with it
const justFetched = new Set();

// Goes up when the scout, team or event changes, so a page still downloading
// for the old one is not kept
let sessionChanges = 0;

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

self.addEventListener('message', event => {
    if (event.data && event.data.keep) event.waitUntil(keepPages(event.data.keep));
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
        sessionChanges += 1;
        await caches.delete(PAGE_CACHE);
        return fetch(request).catch(offlinePage);
    }
    if (startsWithAny(url.pathname, LIVE_ONLY)) {
        return fetch(request).catch(offlinePage);
    }

    const anyRobot = ANY_ROBOT_PAGES.includes(url.pathname);
    const key = anyRobot ? url.pathname : request;
    const saved = await savedPage(key);
    if (saved && justFetched.delete(request.url)) return saved;
    const fresh = fetchAndSave(request, key);

    if (!saved) return fresh.catch(() => (url.pathname === '/' ? savedHome() : offlinePage()));
    if (anyRobot) {
        event.waitUntil(fresh.catch(() => {}));
        return saved;
    }

    const first = await Promise.race([fresh.catch(() => null), sleep(PATIENCE).then(() => null)]);
    if (first) return first;
    // Let it finish, then tell the page, which swaps the saved copy for it
    event.waitUntil(fresh.then(response => response.ok && freshIsIn(event)).catch(() => {}));
    return savedCopy(saved);
}

async function freshIsIn(event) {
    const client = await self.clients.get(event.resultingClientId);
    if (!client) return;
    justFetched.add(event.request.url);
    client.postMessage({ fresh: true });
}

async function savedPage(key) {
    const cache = await caches.open(PAGE_CACHE);
    return cache.match(key, { ignoreVary: true });
}

async function fetchAndSave(request, key) {
    const session = sessionChanges;
    const response = await fetch(request);
    // A redirect means this wasn't the page asked for (e.g. sent to sign in)
    if (response.ok && !response.redirected && session === sessionChanges) {
        const cache = await caches.open(PAGE_CACHE);
        await cache.put(key, await stamped(response.clone()));
    }
    return response;
}

// Have these pages on the phone before they are needed
async function keepPages(paths) {
    for (const path of paths) {
        const saved = await savedPage(path);
        if (saved && Date.now() - Number(saved.headers.get('X-Saved-At')) < KEEP_FRESH) continue;
        await fetchAndSave(new Request(path, { credentials: 'same-origin' }), path).catch(() => {});
    }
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

// The site's own address only leads to Home, so it is never saved itself:
// with no signal it shows the saved Home
async function savedHome() {
    const saved = await savedPage(HOME);
    return saved ? savedCopy(saved) : offlinePage();
}

async function offlinePage() {
    return (await caches.match(OFFLINE_PAGE)) || Response.error();
}
