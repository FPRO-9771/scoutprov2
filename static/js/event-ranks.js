// Analytics: each team's rank at the event comes from the league's data source,
// which can be slow. The table renders without it and this fills the Rank column.
// Reads its URL from <table data-ranks-url="..."> and fills <td data-rank="team number">.
(() => {
    const table = document.querySelector('[data-ranks-url]');
    if (!table) return;

    fetch(table.dataset.ranksUrl)
        .then(response => {
            if (!response.ok) throw new Error(`Request failed (${response.status})`);
            return response.json();
        })
        .then(ranks => {
            table.querySelectorAll('[data-rank]').forEach(cell => {
                const rank = ranks[cell.dataset.rank];
                if (!rank) return;
                cell.textContent = rank;
                cell.dataset.value = rank;
            });
            ScoutPro.resortTable(table);  // in case the table is sorted by rank
        })
        .catch(() => {});  // the column keeps its dashes
})();
