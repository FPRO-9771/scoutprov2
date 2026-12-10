// Shared behaviour for every page. outbox.js and the page-specific scripts
// (scout-fields.js, match-picker.js, remote-summary.js) build on the ScoutPro object defined here.
const ScoutPro = {};

// --- Waiting ---------------------------------------------------------------
// A tap that leads to another page shows a progress bar straight away, then
// words if the wait drags on, so a slow signal never looks like a broken app.
// The words (and jokes) live in templates/components/waiting.html.
ScoutPro.busy = (() => {
    const SHOW_BAR_AFTER = 150;     // ms: quick loads never flash the bar
    const SLOW_AFTER = 4000;
    const STUCK_AFTER = 12000;

    const el = document.getElementById('busy');
    const note = el.querySelector('.busy-note');
    const text = el.querySelector('[data-busy-text]');
    const retry = el.querySelector('[data-busy-retry]');
    const slowQuips = JSON.parse(el.dataset.slow);
    const stuckQuips = JSON.parse(el.dataset.stuck);
    const pick = list => list[Math.floor(Math.random() * list.length)];
    let timers = [];
    let retryUrl = null;

    function say(message, canRetry) {
        text.textContent = message;
        retry.hidden = !(canRetry && retryUrl);
        note.hidden = false;
    }

    // kind: 'load' (going to a page) or 'save' (sending a form).
    // url: where "Try again" should go; leave out for saves.
    function start(kind, url) {
        stop();
        retryUrl = url || null;
        const saving = kind === 'save';
        timers = [
            setTimeout(() => { el.hidden = false; }, SHOW_BAR_AFTER),
            setTimeout(() => say(`${saving ? 'Saving' : 'Loading'}… ${pick(slowQuips)}`, false), SLOW_AFTER),
            setTimeout(() => say(pick(stuckQuips) + (saving ? ` ${el.dataset.saveWarning}` : ''), true), STUCK_AFTER),
        ];
    }

    function stop() {
        timers.forEach(clearTimeout);
        timers = [];
        el.hidden = true;
        note.hidden = true;
    }

    retry.addEventListener('click', () => {
        const url = retryUrl;
        start('load', url);
        window.location.href = url;
    });

    return { start, stop };
})();

// Links to another page of the app
document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (link.target === '_blank' || link.hasAttribute('download')) return;
    if (link.origin !== window.location.origin) return;
    // Another place on this page (e.g. the match list showing one match): nothing loads
    if (link.hash && link.pathname === window.location.pathname && link.search === window.location.search) return;
    if (link.getAttribute('href').startsWith('#')) return;
    ScoutPro.busy.start('load', link.href);
});

// Forms: show progress, and ignore a second tap on the button
document.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || form.dataset.outbox) return;     // outbox.js handles those
    if (form.dataset.submitting) {
        event.preventDefault();
        return;
    }
    form.dataset.submitting = 'true';
    ScoutPro.busy.start(form.method === 'post' ? 'save' : 'load');
});

// Arriving (including coming back with the Back button): nothing is pending
window.addEventListener('pageshow', () => {
    ScoutPro.busy.stop();
    document.querySelectorAll('form[data-submitting]').forEach(form => {
        delete form.dataset.submitting;
    });
});

// --- Small interactions ----------------------------------------------------
// Tabs: <button class="nav-link" data-tab="#pane"> shows <div class="tab-pane" id="pane">
ScoutPro.showTab = selector => {
    const pane = document.querySelector(selector);
    const button = document.querySelector(`[data-tab="${selector}"]`);
    pane.parentElement.querySelectorAll(':scope > .tab-pane').forEach(other => {
        other.classList.toggle('active', other === pane);
    });
    button.closest('.nav').querySelectorAll('.nav-link').forEach(other => {
        other.classList.toggle('active', other === button);
    });
};

document.addEventListener('click', event => {
    const target = event.target.closest('[data-tab], [data-toggle], [data-dismiss], [data-open-dialog], [data-close-dialog], [data-copy]');
    if (!target) return;
    const data = target.dataset;
    if (data.tab) ScoutPro.showTab(data.tab);
    // Show / hide another element: <button data-toggle="#details">
    if (data.toggle) document.querySelectorAll(data.toggle).forEach(el => { el.hidden = !el.hidden; });
    // Remove the enclosing message: <button data-dismiss=".alert">
    if (data.dismiss) target.closest(data.dismiss).remove();
    // Confirmation dialogs: <button data-open-dialog="#id"> and <button data-close-dialog>
    if (data.openDialog) document.querySelector(data.openDialog).showModal();
    if ('closeDialog' in data) target.closest('dialog').close();
    // Copy text for pasting elsewhere: <button data-copy="the text">
    if (data.copy && navigator.clipboard) navigator.clipboard.writeText(data.copy).then(() => ScoutPro.toast('copied'));
});

// The header menu (<details class="nav-menu">) closes on a tap anywhere else, on Escape,
// and when the page is come back to
(() => {
    const menu = document.querySelector('.nav-menu');
    if (!menu) return;
    const close = () => { menu.open = false; };
    document.addEventListener('click', event => { if (!menu.contains(event.target)) close(); });
    document.addEventListener('keydown', event => { if (event.key === 'Escape') close(); });
    window.addEventListener('pageshow', close);
})();

// --- Icons and text --------------------------------------------------------
// Same output as the icon() template helper, for markup built in scripts
ScoutPro.icon = name =>
    `<svg class="icon" aria-hidden="true"><use href="${document.body.dataset.icons}#${name}"></use></svg>`;

ScoutPro.escapeHtml = value => {
    const div = document.createElement('div');
    div.textContent = value == null ? '' : String(value);
    return div.innerHTML;
};

// Pages the phone keeps for any match are written with patterns like
// data-fill="Match {number}"; fill() completes them once the script knows which.
ScoutPro.fillText = (pattern, values) => pattern.replace(/\{(\w+)\}/g, (_, key) => values[key] ?? '');

ScoutPro.fill = (root, values) => {
    root.querySelectorAll('[data-fill]').forEach(el => {
        el.textContent = ScoutPro.fillText(el.dataset.fill, values);
    });
};

// --- Times -----------------------------------------------------------------
// <span class="next-match-time" data-unix="..."> -> "in ~12 min (10:42 AM)"
document.querySelectorAll('.next-match-time[data-unix]').forEach(el => {
    const unix = parseInt(el.dataset.unix, 10);
    if (!unix) return;
    const minutes = Math.round((unix * 1000 - Date.now()) / 60000);
    const time = new Date(unix * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    if (minutes > 0 && minutes < 180) {
        el.textContent = `in ~${minutes} min (${time})`;
    } else if (minutes <= 0 && minutes > -30) {
        el.textContent = `starting now (${time})`;
    } else {
        el.textContent = time;
    }
});

// <p class="freshness" data-updated-unix="..." data-text="Match schedule updated {when}">
(() => {
    const labels = document.querySelectorAll('.freshness[data-updated-unix]');
    function refresh() {
        labels.forEach(el => {
            const then = parseInt(el.dataset.updatedUnix, 10) * 1000;
            const minutes = Math.floor((Date.now() - then) / 60000);
            let when = `at ${new Date(then).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
            if (minutes < 1) when = 'just now';
            else if (minutes < 60) when = `${minutes} min ago`;
            el.textContent = el.dataset.text.replace('{when}', when);
        });
    }
    refresh();
    if (labels.length) setInterval(refresh, 30000);
})();

// --- "Show all" buttons ----------------------------------------------------
// <button data-show-more="#table" data-more="Show all (9)" data-less="Show top 5">
// toggles the rows marked .is-extra inside the target. A button holding only an icon
// (.show-more-chevron) takes the words as its aria-label; the chevron turns on aria-expanded.
document.querySelectorAll('[data-show-more]').forEach(button => {
    const extras = document.querySelectorAll(`${button.dataset.showMore} .is-extra`);
    button.addEventListener('click', () => {
        const expand = button.getAttribute('aria-expanded') !== 'true';
        extras.forEach(row => row.classList.toggle('d-none', !expand));
        button.setAttribute('aria-expanded', expand);
        const words = expand ? button.dataset.less : button.dataset.more;
        if (button.firstElementChild) button.setAttribute('aria-label', words);
        else button.textContent = words;
    });
});

// --- Tables ----------------------------------------------------------------
// Rows that open a page: <tr data-href="...">
document.querySelectorAll('tr[data-href]').forEach(row => {
    row.addEventListener('click', () => {
        ScoutPro.busy.start('load', row.dataset.href);
        window.location.href = row.dataset.href;
    });
});

// Sortable columns: <th class="sortable" data-col="2">; cells may carry data-value.
// The column a table is sorted by has data-sort="asc" or "desc".
// <table data-remember-sort="name"> opens sorted the way it was last left on this phone.
ScoutPro.sortTable = (table, col, direction) => {
    table.querySelectorAll('th.sortable').forEach(th => {
        th.dataset.sort = th.dataset.col === String(col) ? direction : '';
    });
    const value = row => {
        const cell = row.cells[col];
        const number = parseFloat(cell.dataset.value !== undefined ? cell.dataset.value : cell.textContent);
        return Number.isNaN(number) ? -999 : number;
    };
    const tbody = table.querySelector('tbody');
    Array.from(tbody.rows)
        .sort((a, b) => (direction === 'asc' ? value(a) - value(b) : value(b) - value(a)))
        .forEach(row => tbody.appendChild(row));
};

// Sorts the table again by the column it is already sorted by, after its cells change.
ScoutPro.resortTable = table => {
    const th = table.querySelector('th.sortable[data-sort="asc"], th.sortable[data-sort="desc"]');
    if (th) ScoutPro.sortTable(table, parseInt(th.dataset.col, 10), th.dataset.sort);
};

document.querySelectorAll('th.sortable').forEach(th => {
    th.addEventListener('click', () => {
        const table = th.closest('table');
        const direction = th.dataset.sort === 'asc' ? 'desc' : 'asc';
        ScoutPro.sortTable(table, parseInt(th.dataset.col, 10), direction);
        if (table.dataset.rememberSort) {
            localStorage.setItem(`scoutpro.sort.${table.dataset.rememberSort}`, `${th.dataset.col}:${direction}`);
        }
    });
});

document.querySelectorAll('table[data-remember-sort]').forEach(table => {
    const [col, direction] = (localStorage.getItem(`scoutpro.sort.${table.dataset.rememberSort}`) || '').split(':');
    if (table.querySelector(`th.sortable[data-col="${col}"]`) && ['asc', 'desc'].includes(direction)) {
        ScoutPro.sortTable(table, parseInt(col, 10), direction);
    }
});

// --- Toast -----------------------------------------------------------------
// ScoutPro.toast('saved') shows the message in <div id="toast" data-saved="...">.
// ScoutPro.toastOnNextPage('saved') shows it after the page that's about to load.
ScoutPro.toast = key => {
    const el = document.getElementById('toast');
    el.textContent = el.dataset[key];
    el.hidden = false;
    el.addEventListener('animationend', () => { el.hidden = true; }, { once: true });
};

ScoutPro.toastOnNextPage = key => sessionStorage.setItem('scoutpro.toast', key);

window.addEventListener('pageshow', () => {
    const key = sessionStorage.getItem('scoutpro.toast');
    if (!key) return;
    sessionStorage.removeItem('scoutpro.toast');
    ScoutPro.toast(key);
});

// --- Slow or missing signal ------------------------------------------------
// The service worker (templates/sw.js) keeps static files and visited pages on
// the phone. When it had to show a saved copy, it marks <body data-saved-at>.
// <body data-keep-pages> lists the pages it should have ready before the signal
// goes: the match and robot lists and their forms, enough to scout anything.
if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js');
    // The fresh page behind a saved copy has arrived: show it, unless the scout
    // is in a form (its answers are safe either way, but don't move it under them)
    navigator.serviceWorker.addEventListener('message', event => {
        if (event.data && event.data.fresh && !document.querySelector('form[data-outbox]')) window.location.reload();
    });
    const keep = document.body.dataset.keepPages;
    if (keep) {
        navigator.serviceWorker.ready.then(registration => {
            registration.active.postMessage({ keep: keep.split(' ') });
        });
    }
}

(() => {
    const savedAt = parseInt(document.body.dataset.savedAt, 10);
    if (!savedAt) return;
    const note = document.getElementById('saved-copy');
    const time = new Date(savedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    note.querySelector('[data-saved-copy-text]').textContent = note.dataset.text.replace('{time}', time);
    note.hidden = false;
})();

// The offline page keeps trying until the signal is back
(() => {
    const offline = document.getElementById('offline');
    if (!offline) return;
    const retry = () => window.location.reload();
    window.addEventListener('online', retry);
    setInterval(retry, parseInt(offline.dataset.retrySeconds, 10) * 1000);
})();
