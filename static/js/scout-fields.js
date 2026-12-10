// Loaded by the scouting forms, after app.js.
// Behaviour for the generic scouting controls in templates/scouting/_fields.html.
// Badges are native radios/checkboxes, so only counters, conditional fields
// and the "next tab" buttons need script.

document.querySelectorAll('.scout-counter').forEach(counter => {
    const input = counter.querySelector('input');
    const output = counter.querySelector('.counter-value');
    const min = Number(counter.dataset.min);
    const max = Number(counter.dataset.max);

    counter.querySelectorAll('.counter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const next = Math.max(min, Math.min(max, Number(input.value) + Number(btn.dataset.step)));
            input.value = next;
            output.textContent = next;
            if (navigator.vibrate) navigator.vibrate(10);
        });
    });
});

// Fields that only appear once another field has one of the listed values
function refreshConditionalFields() {
    document.querySelectorAll('.scout-field[data-show-key]').forEach(field => {
        const checked = document.querySelector(`input[name="${field.dataset.showKey}"]:checked`);
        const values = field.dataset.showValues.split(',');
        field.hidden = !(checked && values.includes(checked.value));
    });
}
document.addEventListener('change', refreshConditionalFields);

document.querySelectorAll('.next-tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        ScoutPro.showTab(btn.dataset.next);
        window.scrollTo({top: 0});
    });
});

// --- Don't lose work in progress -------------------------------------------
// The form is copied to this phone on every tap, so a reload, a wrong Back or a
// closed tab doesn't cost two minutes of counting. If this robot's report is
// still in the outbox (saved, not yet sent), the form opens showing that.
//
// The match form and the robot form are each one page the phone keeps, for
// every robot. The address says which (?match=<id>&number=<match number>&team=
// <team number>, or just ?team=), and the form's {patterns} are completed from
// that before anything else.
//
// A form marked data-changes-only (the robot form, which several scouts add to)
// also sends the names of the fields this scout touched, as _changed, and the
// server changes only those.
(() => {
    const form = document.querySelector('form[data-outbox]');
    if (!form) return;

    const anyRobot = 'address' in form.dataset;
    if (anyRobot) {
        const asked = Object.fromEntries(new URLSearchParams(window.location.search));
        const patterns = form.dataset.address + form.dataset.outbox + form.dataset.next;
        const needed = [...patterns.matchAll(/\{(\w+)\}/g)].map(found => asked[found[1]]);
        if (!needed.every(value => /^\d+$/.test(value))) {
            window.location.replace(document.querySelector('.back-btn').href);
            return;
        }
        form.action = ScoutPro.fillText(form.dataset.address, asked);
        form.dataset.outbox = ScoutPro.fillText(form.dataset.outbox, asked);
        form.dataset.next = ScoutPro.fillText(form.dataset.next, asked);
        document.querySelector('.back-btn').href = form.dataset.next;
        ScoutPro.fill(document, asked);
    }

    const address = new URL(form.action).pathname;     // where this report is saved
    const draftKey = `scoutpro.draft:${address}`;
    const changed = new Set();      // names of the fields this scout has touched

    function noteChanged(name) {
        if (!name || name.startsWith('_') || changed.has(name)) return;
        changed.add(name);
        if ('changesOnly' in form.dataset) {
            form.insertAdjacentHTML('beforeend', '<input type="hidden" name="_changed">');
            form.lastElementChild.value = name;
        }
    }

    // Put a report into the form: every field, or only those `wanted` says yes to
    function fill(values, wanted = () => true) {
        form.querySelectorAll('input[type="radio"], input[type="checkbox"]').forEach(input => {
            if (wanted(input.name)) input.checked = values.getAll(input.name).includes(input.value);
        });
        form.querySelectorAll('.scout-counter').forEach(counter => {
            const input = counter.querySelector('input');
            if (!values.has(input.name) || !wanted(input.name)) return;
            input.value = values.get(input.name);
            counter.querySelector('.counter-value').textContent = input.value;
        });
        form.querySelectorAll('textarea').forEach(area => {
            if (values.has(area.name) && wanted(area.name)) area.value = values.get(area.name);
        });
        refreshConditionalFields();
    }

    // First, what this phone has: a draft, or a report saved but not yet sent.
    // On a changes-only form that is just the fields this scout touched.
    const changesOnly = 'changesOnly' in form.dataset;
    const waiting = ScoutPro.outbox.waitingFor(address);
    const draft = localStorage.getItem(draftKey);
    const mine = draft || waiting ? new URLSearchParams(draft || waiting.body) : null;
    if (mine && changesOnly) {
        mine.getAll('_changed').forEach(noteChanged);
        fill(mine, name => changed.has(name));
    } else if (mine) {
        fill(mine);
    }

    // Then what the server has, under whatever the scout has touched. Asked for
    // once the form is on screen, so opening it never waits on the signal.
    if (anyRobot && (changesOnly || !mine)) {
        fetch(`${address}/report`)
            .then(response => response.json())
            .then(report => fill(new URLSearchParams(report.body), name => !changed.has(name)))
            .catch(() => {});
    }

    // <input data-save-now="purple-alliance" data-label="Purple Alliance">: an
    // answer about the team rather than this report, saved the moment it is
    // tapped (to the form's address + /purple-alliance) instead of with the form.
    form.querySelectorAll('[data-save-now]').forEach(input => {
        input.addEventListener('change', () => {
            const body = new URLSearchParams({ [input.name]: input.checked ? input.value : '' });
            ScoutPro.outbox.keep(`${address}/${input.dataset.saveNow}`, body.toString(),
                                 `${input.dataset.label}: ${form.dataset.outbox}`);
            ScoutPro.toast('saved');
        });
    });

    const keep = event => {
        const counter = event.target.closest('.scout-counter');
        noteChanged((counter ? counter.querySelector('input') : event.target).name);
        localStorage.setItem(draftKey, new URLSearchParams(new FormData(form)).toString());
    };
    form.addEventListener('change', keep);
    form.addEventListener('click', event => { if (event.target.closest('.counter-btn')) keep(event); });
    form.addEventListener('input', keep);
    form.addEventListener('outbox:saved', () => localStorage.removeItem(draftKey));
})();
