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
        const tabBtn = document.querySelector(`[data-bs-target="${btn.dataset.next}"]`);
        bootstrap.Tab.getOrCreateInstance(tabBtn).show();
        window.scrollTo({top: 0});
    });
});
