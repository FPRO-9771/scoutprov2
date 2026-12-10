// Loaded by the match list (templates/scouting/match_list.html), after app.js.
// The list carries every match's teams, so choosing a match and then a robot
// needs no request, and works with no signal:
//
//   /scout/matches          the list of matches
//   /scout/matches#m12      the teams in the match with id 12
//
// Each robot links to the match form, which the phone also keeps
// (see scout-fields.js).
(() => {
    const picker = document.querySelector('[data-match-picker]');
    const listView = picker.querySelector('[data-view="list"]');
    const matchView = picker.querySelector('[data-view="match"]');
    const rowTemplate = document.getElementById('team-row');
    const names = JSON.parse(picker.dataset.teams);
    // Who to scout next (PriorityService.scouting_plan): {team: {role, reports, tier}}
    const plan = JSON.parse(picker.dataset.plan);
    const purple = JSON.parse(picker.dataset.purple);     // numbers of the Purple Alliance teams
    const lucky = JSON.parse(picker.dataset.lucky);       // numbers of the lucky bots

    function teamRow(match, team) {
        const row = rowTemplate.content.firstElementChild.cloneNode(true);
        const count = JSON.parse(match.counts || '{}')[team];
        row.href = `${picker.dataset.form}?match=${match.match}&number=${match.number}&team=${team}`;
        ScoutPro.fill(row, { team, name: names[team], count });
        const { role, reports = 0, tier } = plan[team] || {};
        row.querySelectorAll('[data-role]').forEach(badge => {
            badge.hidden = badge.dataset.role !== role;
            badge.classList.toggle('priority-glow', tier === 1);
        });
        const pips = row.querySelector('[data-pips]');
        pips.setAttribute('aria-label', ScoutPro.fillText(pips.dataset.label, { reports }));
        [...pips.children].forEach((pip, n) => pip.classList.toggle('is-filled', n < reports));
        row.querySelector('[data-purple]').hidden = !purple.includes(Number(team));
        row.querySelector('[data-lucky]').hidden = !lucky.includes(Number(team));
        row.querySelector('[data-scouted]').hidden = !count;
        row.querySelector('[data-outbox-mark]').dataset.outboxMark = `/scout/match/${match.match}/team/${team}`;
        ScoutPro.outbox.mark(row);
        return row;
    }

    function show() {
        const wanted = /^#m(\d+)$/.exec(window.location.hash);
        const button = wanted && picker.querySelector(`[data-match="${wanted[1]}"]`);
        listView.hidden = Boolean(button);
        matchView.hidden = !button;
        if (!button) return;

        const match = button.dataset;
        ScoutPro.fill(matchView, match);
        ['red', 'blue'].forEach(alliance => {
            const teams = match[alliance] ? match[alliance].split(',') : [];
            matchView.querySelector(`[data-alliance="${alliance}"]`).replaceChildren(...teams.map(team => teamRow(match, team)));
        });
        window.scrollTo({ top: 0 });
    }

    window.addEventListener('hashchange', show);
    show();
})();
