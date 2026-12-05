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
(() => {
    const form = document.querySelector('form[data-outbox]');
    if (!form) return;
    const draftKey = `scoutpro.draft:${window.location.pathname}`;

    function fill(values) {
        form.querySelectorAll('input[type="radio"], input[type="checkbox"]').forEach(input => {
            input.checked = values.getAll(input.name).includes(input.value);
        });
        form.querySelectorAll('.scout-counter').forEach(counter => {
            const input = counter.querySelector('input');
            if (!values.has(input.name)) return;
            input.value = values.get(input.name);
            counter.querySelector('.counter-value').textContent = input.value;
        });
        form.querySelectorAll('textarea').forEach(area => {
            if (values.has(area.name)) area.value = values.get(area.name);
        });
        refreshConditionalFields();
    }

    const waiting = ScoutPro.outbox.waitingFor(window.location.pathname);
    const draft = localStorage.getItem(draftKey);
    if (draft || waiting) fill(new URLSearchParams(draft || waiting.body));

    const keep = () => localStorage.setItem(draftKey, new URLSearchParams(new FormData(form)).toString());
    form.addEventListener('change', keep);
    form.addEventListener('click', event => { if (event.target.closest('.counter-btn')) keep(); });
    form.addEventListener('input', keep);
    form.addEventListener('outbox:saved', () => localStorage.removeItem(draftKey));
})();
