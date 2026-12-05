// Match prep and team pages: rankings, past events and videos come from the
// league's data source, which can be slow. The page renders without them and
// this fills them in. Reads its URL from <div id="remote-status" data-url="...">
// (the status_note macro) and fills the slots the team_summary macro leaves.
(() => {
    const status = document.getElementById('remote-status');
    if (!status) return;
    const { icon, escapeHtml } = ScoutPro;

    function ranksTable(summary) {
        const rows = [];
        if (summary.rank) rows.push(['Current', summary.rank]);
        (summary.past_events || []).forEach(event => rows.push([event.name, event.rank]));
        if (!rows.length) return '';
        const body = rows.map(([label, rank]) =>
            `<tr><td class="text-muted text-truncate">${escapeHtml(label)}</td>` +
            `<td class="fw-bold text-end">#${escapeHtml(rank)}</td></tr>`).join('');
        return `<table class="table table-sm prep-ranks-table mb-2"><tbody>${body}</tbody></table>`;
    }

    function videosButton(teamId) {
        return `<button class="btn btn-sm btn-outline-primary flex-grow-1" type="button" ` +
            `data-toggle="#videos-${teamId}">${icon('play-circle')} Videos</button>`;
    }

    function videosList(teamId, videos) {
        const links = videos.map(video =>
            `<a href="${escapeHtml(video.url)}" target="_blank" rel="noopener" class="d-block small mb-1">` +
            `${icon('box-arrow-up-right')} ${escapeHtml(video.label)}</a>`).join('');
        return `<div class="mt-2" id="videos-${teamId}" hidden>${links}</div>`;
    }

    function fill(selector, html) {
        const slot = document.querySelector(selector);
        if (slot) slot.outerHTML = html;
    }

    fetch(status.dataset.url)
        .then(response => {
            if (!response.ok) throw new Error(`Request failed (${response.status})`);
            return response.json();
        })
        .then(summaries => {
            Object.entries(summaries).forEach(([teamId, summary]) => {
                const videos = summary.videos || [];
                fill(`[data-remote-rank="${teamId}"]`, ranksTable(summary));
                fill(`[data-remote-videos-btn="${teamId}"]`, videos.length ? videosButton(teamId) : '');
                fill(`[data-remote-videos-collapse="${teamId}"]`, videos.length ? videosList(teamId, videos) : '');
            });
            status.hidden = true;
        })
        .catch(() => {
            status.classList.replace('alert-info', 'alert-warning');
            status.querySelector('.spinner').hidden = true;
            status.querySelector('[data-status-text]').textContent = status.dataset.failed;
        });
})();
