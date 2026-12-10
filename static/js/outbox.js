// The outbox: scouting reports are saved on this phone the moment the scout taps
// Save, then sent in the background, again and again until they arrive. A lost
// signal never loses a report. Loaded on every page, after app.js.
//
// A form opts in with:
//   <form data-outbox="Team 123 in match 4" data-next="/where/to/go/after" ...>
//
// Sending the same report twice is harmless: the server keeps one report per
// scout, robot and match, and the later one replaces the earlier.
//
// While any report is still on the phone the header shows a badge with how many
// (no badge = everything sent); tapping it lists them. A robot whose report is
// waiting is marked in the lists: <span data-outbox-mark="/address/it/saves/to">.
// A single answer that shouldn't wait for its form's Save button goes in with
// ScoutPro.outbox.keep(url, body, label) (the Purple Alliance button).
//
// Reports live in localStorage under 'scoutpro.outbox' as a list of:
//   { url, body, label, userId, userName, eventId, savedAt, rejected }
ScoutPro.outbox = (() => {
    const STORE = 'scoutpro.outbox';
    const RETRY_EVERY = 15000;
    const SEND_TIMEOUT = 20000;
    const HEAD_START = 1500;                // ms a save gets to arrive before moving on

    const me = document.body.dataset.userId;        // empty when signed out and on the offline page
    const badge = document.getElementById('outbox-badge');      // not on the offline page
    const dialog = document.getElementById('outbox-dialog');
    const waitingNote = document.getElementById('outbox-waiting');
    const rejectedNote = document.getElementById('outbox-rejected');
    let sending = false;
    let signedOut = false;

    const read = () => JSON.parse(localStorage.getItem(STORE) || '[]');
    const write = reports => localStorage.setItem(STORE, JSON.stringify(reports));
    const remove = report => write(read().filter(r => r.url !== report.url || r.savedAt !== report.savedAt));
    const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

    function add(report) {
        // A newer report for the same robot and match replaces the one still waiting
        write([...read().filter(r => r.url !== report.url), report]);
    }

    // The report still waiting for this form's address, if any
    function waitingFor(url) {
        return read().find(r => r.url === url && !r.rejected);
    }

    async function post(report) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), SEND_TIMEOUT);
        try {
            return await fetch(report.url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-Outbox': '1' },
                body: report.body,
                signal: controller.signal,
            });
        } finally {
            clearTimeout(timer);
        }
    }

    // The server forgot who we are (e.g. the phone dropped its session). The
    // remembered-scout cookie signs us back in; then re-pick the report's event.
    async function signBackIn(report) {
        await fetch('/login');
        if (report.eventId) await fetch(`/events?event_id=${report.eventId}`);
    }

    // Returns true if it's worth trying the next report now
    async function send(report) {
        let response;
        try {
            response = await post(report);
            if (response.status === 401) {
                await signBackIn(report);
                response = await post(report);
            }
        } catch (error) {
            return false;                           // no signal: try again later
        }
        if (response.ok) {
            remove(report);
            return true;
        }
        if (response.status === 401) {
            signedOut = true;
            return false;
        }
        if (response.status >= 400 && response.status < 500) {
            // The server will never take this one (e.g. the match was deleted).
            // Keep it where a mentor can see it rather than dropping it.
            write(read().map(r => (r.url === report.url && r.savedAt === report.savedAt ? { ...r, rejected: true } : r)));
            return true;
        }
        return false;                               // server trouble: try again later
    }

    async function flush() {
        if (sending || !me) return;
        sending = true;
        signedOut = false;
        try {
            for (const report of read().filter(r => !r.rejected && r.userId === me)) {
                if (!await send(report)) break;
            }
        } finally {
            sending = false;
            render();
        }
    }

    function show(note, text) {
        note.querySelector('[data-outbox-text]').textContent = text;
        note.hidden = false;
    }

    // "Not sent yet" on the robots in a list whose reports are still here
    function mark(root = document) {
        root.querySelectorAll('[data-outbox-mark]').forEach(el => { el.hidden = !waitingFor(el.dataset.outboxMark); });
    }

    function list(reports) {
        const rowTemplate = document.getElementById('outbox-row');
        dialog.querySelector('[data-outbox-title]').textContent = reports.length === 1
            ? dialog.dataset.one : dialog.dataset.many.replace('{n}', reports.length);
        dialog.querySelector('[data-outbox-list]').replaceChildren(...reports.map(report => {
            const row = rowTemplate.content.firstElementChild.cloneNode(true);
            const time = new Date(report.savedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
            let note = dialog.dataset.mine;
            if (report.rejected) note = dialog.dataset.rejected;
            else if (report.userId !== me) note = dialog.dataset.otherScout;
            ScoutPro.fill(row, { label: report.label, note: ScoutPro.fillText(note, { time, name: report.userName }) });
            return row;
        }));
    }

    function render() {
        const reports = read();
        const rejected = reports.filter(r => r.rejected);
        const waiting = reports.filter(r => !r.rejected);
        const mine = waiting.filter(r => r.userId === me);
        const others = waiting.filter(r => r.userId !== me);

        if (badge) {
            badge.hidden = !reports.length;
            badge.querySelector('[data-outbox-count]').textContent = reports.length;
            if (reports.length) list(reports);
            else if (dialog.open) dialog.close();
        }
        mark();

        // Lines only for when someone has to do something
        waitingNote.hidden = true;
        if (signedOut && mine.length) {
            show(waitingNote, waitingNote.dataset.signedOut.replace('{n}', mine.length));
        } else if (others.length && me) {
            show(waitingNote, waitingNote.dataset.otherScout
                .replace('{n}', others.length).replaceAll('{name}', others[0].userName));
        }

        rejectedNote.hidden = !rejected.length;
        if (rejected.length) {
            show(rejectedNote, rejectedNote.dataset.text.replace('{who}', rejected.map(r => r.label).join(', ')));
        }
    }

    // Keep a report on the phone and start sending it. Resolves once the try is over.
    function keep(url, body, label) {
        add({
            url, body, label,
            userId: me,
            userName: document.body.dataset.userName,
            eventId: document.body.dataset.eventId,
            savedAt: Date.now(),
        });
        return flush();
    }

    // Save: keep the report on the phone, give it a moment to arrive, move on
    document.addEventListener('submit', async event => {
        const form = event.target;
        if (!form.dataset.outbox) return;
        event.preventDefault();
        if (form.dataset.submitting) return;
        form.dataset.submitting = 'true';

        const sent = keep(new URL(form.action).pathname,
                          new URLSearchParams(new FormData(form)).toString(), form.dataset.outbox);
        form.dispatchEvent(new CustomEvent('outbox:saved'));
        ScoutPro.toastOnNextPage('saved');
        ScoutPro.busy.start('load', form.dataset.next);
        await Promise.race([sent, sleep(HEAD_START)]);
        window.location.href = form.dataset.next;
    });

    dialog.querySelector('[data-outbox-send]').addEventListener('click', flush);

    rejectedNote.querySelector('[data-outbox-discard]').addEventListener('click', () => {
        write(read().filter(r => !r.rejected));
        render();
    });

    // Try whenever there's a chance it will work, and keep trying while any wait
    window.addEventListener('online', flush);
    window.addEventListener('pageshow', flush);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) flush(); });
    setInterval(() => { if (read().length) flush(); else render(); }, RETRY_EVERY);
    render();

    return { waitingFor, flush, mark, keep };
})();
