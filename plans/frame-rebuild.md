# Frame rebuild — clean, fast, calm

Branch: `frame-rebuild`. Separate from the multi-league plan in `README.md` (that work is done).

Who uses this: kids and non-technical parents, on phones, in the stands, on venue
wifi or a weak mobile signal. If a page takes 20 seconds and says nothing, they
decide it's broken and stop scouting.

## Mission goals

**A. Clean.** One way to do each thing. No legacy branches, no one-off patches.
Adding a game or a metric is a small, on-pattern change.

**B. Fast, even on a slow connection.** Anything that can lag is cached, queued or
done in the background. The UI always says whether what's on screen is fresh or
a saved copy, and whether the scout's own work has been sent yet.

**C. Calm.** When something is slow, the app says so in plain words. Nobody should
have to ask "is it broken?".

## Where we start (measured, 40 teams / 80 matches / 320 reports)

| Thing | Today |
|---|---|
| First visit download | ~230 KB over two connections (131 KB is an icon font for 38 icons) |
| Each later page | HTML uncompressed + 3–4 re-checks of static files (`Cache-Control: no-cache`) |
| Scouting one robot | 6 full page loads, ~20 requests |
| Save on a dropped connection | Browser error page; the scout's work is at risk |
| Match form HTML | 20.8 KB raw (3.5 KB if gzipped — it isn't) |
| Analytics page | 188 KB raw, 162 SQL queries |
| Home / match list when the 60s schedule cache expires | Blocks on the external API, up to 10–20s, on a sync worker |
| Code paths per screen | Two: generic game definition, and hard-coded legacy (Rebuilt) |

## Targets

| Thing | Target |
|---|---|
| First visit | ≤ 80 KB, one connection, something on screen as soon as HTML arrives |
| Later pages | One request of ≤ 5 KB; shell paints from the phone's cache |
| Tapping Save | Instant "Saved on this phone", with or without signal; sends itself later |
| Scouting with no signal | Works for any match at the current event once the app has loaded once |
| Any page | ≤ 10 SQL queries; never waits on an external API |
| Code paths per screen | One |

## Principles

- **Server-rendered Flask stays.** Small HTML pages are the right shape for weak
  connections. No SPA, no Node build step: a student can edit a file and reload.
- **One of each.** One base template, one stylesheet, one JS entry point, one save
  path, one stats service. A second way to do something is a bug.
- **Shared UI is a macro or a module, never copy-paste.** Jinja macros in
  `templates/components/`, JS modules in `static/js/`.
- **Every wait has words.** Loading, saving, queued, stale and failed each have one
  shared component and plain-English copy (see "UX language").
- **Tests stay green after every step**, and new behaviour gets tests.

## Phases

| # | Phase | Goal | Size | Status |
|---|-------|------|------|--------|
| 1 | Retire the legacy path | A | M | Done |
| 2 | The frame: assets, shell, components, loading states | A, B, C | M | Next |
| 3 | Save queue and offline | B, C | L | — |
| 4 | Server runtime and freshness | B, C | S–M | — |

### Phase 1 — Retire the legacy path (done)

Rebuilt is history, but its scouting data must stay readable.

1. `web/games/rebuilt.py`: Rebuilt as a game definition (5 match fields, 4 robot
   fields, metrics, column lists), registered in `web/games/__init__.py`.
   Old data keeps its JSON keys, so no data migration. Check the one known
   oddity: `ground_intake` was stored as a boolean.
2. Every game must have a definition. Remove each `if definition … else` branch
   in routes (`scouting`, `analytics`, `matches`, `teams`) and templates
   (`dashboard`, `_team_summary`, `prep_detail`, `teams/detail`).
3. Delete: `templates/scouting/match_input.html`, `robot_input.html`,
   `static/js/match-scouting.js`, `scouting.js`, and the legacy parts of
   `AnalyticsService`. What's left of that service moves to where it's used.
4. Fix the query counts while there: "unscouted matches" in three queries, not two
   per match; match prep loads every robot in one query.
5. A game with no definition is a clear admin-facing error, not a silent fallback.

**Result:** analytics went from 162 queries to 4, match prep from 8 to 5; every
page is within a 10-query budget that `tests/test_games.py` enforces on a
30-match event. That file also checks every definition meets the same contract
and that data saved by the old Rebuilt forms still displays.

**Left for phase 2:** the old forms' CSS (`.fuel-*`, `.ball-dot`,
`.btn-group-toggle`) goes when `styles.css` is split. The unused
`Game.score_config` column and its admin field should go too (needs a migration).

**Done when:** no `definition`-or-legacy branch exists; Rebuilt events still show
their analytics, team pages and match prep; every page ≤ 10 queries (asserted in
a test); test suite green.

### Phase 2 — The frame

1. **Assets.** Self-host Bootstrap (CSS + only the JS we use). Replace the icon
   font with an SVG sprite of the icons in use. WhiteNoise: compression,
   fingerprinted filenames, cache forever. Flask-Compress for HTML.
2. **Shell.** New `base.html`: one connection, one small stylesheet, deferred
   scripts, inline first-paint spinner with a message. Split `styles.css` by
   concern and delete what's unused.
3. **Components.** `templates/components/`: page header, card, list row, banner,
   status pill, empty state, loading state. Pages use these; no page writes its
   own header or alert markup.
4. **JS.** One entry point (`static/js/app.js`) loading small ES modules:
   navigation progress, form helpers, time formatting, status area. No inline
   scripts in templates.
5. **Loading states (goal C).** A progress bar on every navigation and submit.
   After 4s it adds words; after 12s it reassures and offers "Try again".
6. **Session.** Permanent session and a remembered event, so a phone that drops
   its session doesn't walk the scout back through login and event picking.

**Done when:** first visit ≤ 80 KB on one connection; later pages one request
≤ 5 KB; no inline `<script>` or `style=` in templates; every page uses the
components; a throttled "Slow 3G" walkthrough never shows a blank or silent screen.

### Phase 3 — Save queue and offline

1. **Outbox.** Every scouting form saves to the phone first (IndexedDB), shows
   "Saved on this phone", then sends in the background with retry. Saves are
   already upserts on match + team + scout, so a retry can't duplicate.
   The server accepts JSON on the existing save routes.
2. **Queue UI.** A status pill in the header on every page: nothing when all
   sent; "2 reports waiting to send" when not. Tap it for the list, each with
   its state, and a "Send now" button. Never lose an item silently: a report
   the server rejects stays in the list with the reason.
3. **Service worker.** Static shell: cache first. Pages: network with a short
   timeout, falling back to the saved copy with a "saved copy" banner.
4. **Event pack.** One small JSON per event (matches, teams, form definition
   version) fetched on event select and refreshed in the background, so match
   list → teams → form works with no signal at all.
5. **Drafts.** A half-filled form survives a reload or an accidental back.

**Done when:** with the network off after one load, a scout can pick any match,
fill the form, tap Save and see it queued; turning the network on sends it
without a tap; killing and reopening the browser keeps the queue.

### Phase 4 — Server runtime and freshness

1. External data never blocks a page: serve the last copy, refresh in the
   background, short timeouts (3s). Threaded gunicorn workers.
2. Every block of external or computed data carries an "as of" time, shown with
   the shared freshness label.
3. Analytics and match prep: render the frame at once, lazy-load heavy tables.
4. Check the Heroku dyno type doesn't sleep on event days.

**Done when:** with the external API unreachable, every page still loads in normal
time and says how old its schedule data is.

## UX language

One vocabulary, used everywhere. Short, friendly, no jargon ("signal", not
"network"; "this phone", not "local storage").

| State | What the scout sees |
|---|---|
| Loading, < 4s | Progress bar only |
| Loading, 4–12s | "Loading… the signal here is slow." |
| Loading, > 12s | "Still working — it's not broken, just slow. Hang tight." + Try again |
| Saved, not sent | "Saved on this phone ✓ — will send when there's signal" |
| Sending | "Sending…" |
| Sent | "Sent ✓" (fades) |
| Queue not empty | Header pill: "2 waiting to send" |
| Fresh data | "Updated just now" / "Updated 3 min ago" |
| Saved copy | "Showing a saved copy from 10:42 — no signal right now" |
| Rejected by server | "Couldn't send this one" + plain reason + what to do |

Colours: green = safe/sent, amber = waiting/old, red only for something the
scout must act on.

## Decisions made

- **Refactor in place, not a rewrite.** Models, services, providers and game
  definitions are sound; the delivery layer and the legacy path are what change.
- **No SPA, no build step.**
- **Rebuilt is history:** read-only in practice, kept viewable via a definition.

## Open items

- Confirm the Heroku dyno type (Eco sleeps after 30 minutes idle).
- Phone/browser mix among scouts (iOS Safari limits background sync; the outbox
  must also flush on page open and on a timer — planned for, but worth knowing).
