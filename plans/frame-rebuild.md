# Frame rebuild — clean, fast, calm

Branch: `frame-rebuild`. Separate from the multi-league plan in `README.md` (that work is done).

## Where this stands (2026-12-06) — start here

**Released 2026-12-07** (Cloud Run revision `scoutpro-00006-nwt`, live database copied first to `backups/` in its bucket; desktop Chrome smoke test only, the phone checks below are still to do). All phases are on `frame-rebuild`: 1, 2, 3a and 4 are
3b, 3c and the header badge for unsent reports are on `main` (pushed 2026-12-07). 239 tests passing, no database migrations.

The coach wants this released before the next event (about 2026-12-12), together
with a fix for FTC live data: see `06-ftc-live-data.md`. Pellston (2026-12-05)
ran on the old version and confirmed slow loading is the main problem.

### To release

1. ~~Merge `main` into `frame-rebuild`~~ Done: `Procfile` is `main`'s line
   (one worker, because the database is one local file).
2. **Check phase 4 against Cloud Run.**
   - Done, run locally with the Cloud Run start command and a folder standing in
     for the bucket: `db_backup` saves after an outbox save (JSON answer,
     compressed pages), a repeated save stays one report, page views save nothing.
   - **Still to check on the service itself** (its settings were not readable
     from here): whether CPU is allocated outside requests. If it is not, the
     provider cache's background refresh only makes progress while some other
     request is being served, and may be marked "can't reach" when the site is
     quiet. Instance-based billing (`--no-cpu-throttling`) avoids that.
   - The cache is per process and empty after a cold start, so the first home
     page or match list after one waits on the provider (at most ~9s). One
     always-on instance during event weeks (`--min-instances=1`) avoids it.
3. **Try it on real phones.** Everything was checked in desktop Chrome only.
   On an iPhone and an Android phone: first-visit splash, the save dialog, saving
   with airplane mode on and off again, the saved-copy banner, `/offline`, and
   3b and 3c: open Home once, go to airplane mode, then scout a match and a
   robot never opened before, and turn the signal back on.
4. **Paths never run in a browser:** the outbox signing back in after a 401; the
   "couldn't send, show a mentor" message; two scouts sharing one phone; the
   admin pages (they render in tests but were not looked at).
5. **On the live data:** Admin → Games must show no red warning (every game's
   name has to match a definition: `BioBuzz`, `Rebuilt`). Old Rebuilt scouting
   should still show on team pages and analytics. The local dev database fails
   this: its three FRC events belong to a game named "Reefscape", so every FRC
   page shows "game not set up" until that game is renamed. Check whether live
   is the same before releasing.
6. **Deploy outside an event, with a copy of the live database taken first.**
   Then smoke test: sign in, scout a robot and a match, analytics, match prep.

### After release

- Drop the unused `Game.score_config` column and its admin field (needs a migration).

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
- **Shared UI is a macro or a script, never copy-paste.** Jinja macros in
  `templates/components/`, scripts in `static/js/`, styles in `static/css/app.css`.
- **Every wait has words.** Loading, saving, queued, stale and failed each have one
  shared component and plain-English copy (see "UX language").
- **Tests stay green after every step**, and new behaviour gets tests.

## Phases

| # | Phase | Goal | Size | Status |
|---|-------|------|------|--------|
| 1 | Retire the legacy path | A | M | Done |
| 2 | The frame: assets, shell, components, loading states | A, B, C | M | Done |
| 3 | Save queue and offline | B, C | L | Done (3b not yet tried on a phone) |
| 4 | Server runtime and freshness | B, C | S–M | Done |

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

### Phase 2 — The frame (done)

1. **No CSS framework.** Bootstrap was 44 KB of a 71 KB first visit and the app
   restyled most of what it used, so it is gone. `static/css/app.css` is the whole
   stylesheet: theme, base, layout, components, utilities, app pieces. Tabs,
   show/hide, dialogs (native `<dialog>`) and dismissible messages are a few
   lines in `static/js/app.js`.
2. **Assets.** Everything is served from this site. `static_url()` adds a
   fingerprint of the file's contents, and fingerprinted files are cached
   forever (`web/assets.py`). Flask-Compress brotli-compresses pages and static
   files. Icons are an SVG sprite of only the icons in use
   (`tools/build_icons.py`, `{{ icon('name') }}`). The brand font is woff2.
3. **Shell.** `base.html` paints a loading splash from the HTML alone (the
   stylesheet link sits in the body, after the splash), then the stylesheet's
   last rule swaps it for the page. Scripts are `defer`red.
4. **Components.** `templates/components/ui.html` (page header, empty state,
   team label, error page) and `components/waiting.html` (everything said while
   waiting). `/styleguide` shows every component; it is linked from Admin.
5. **JS.** `static/js/app.js` on every page (one `ScoutPro` object), plus
   `scout-fields.js` and `prep.js` on the pages that need them. Plain scripts,
   not ES modules: a fingerprint can't reach a module's own imports without an
   import map, which older iPhones lack.
6. **Loading states (goal C).** A progress bar on every link and form. After 4s
   a sweating robot and a robotics pun about the slow signal; after 12s "Not
   broken, just slow, like …" and Try again. Saves add "keep this page open".
7. **Session.** Permanent (180 days), so a phone that restarts its browser keeps
   the scout, team and event. Event select goes straight to `/home`.

**Result (40 teams / 80 matches):**

| | Before | After |
|---|---|---|
| First visit | ~230 KB, two connections | ~31 KB, one connection |
| Later pages | HTML + 3–4 static re-checks | one request: match list 2.1 KB, match form 3.8 KB |
| Analytics page | 188 KB | 6.6 KB |

`tests/test_frame.py` keeps it that way: no inline scripts or styles, no assets
from other sites, every class used is defined in `app.css`, every icon used is
in the sprite, fingerprinted files are cached forever, pages are compressed.

**Not done here:** the unused `Game.score_config` column and its admin field
(needs a migration). Checked in desktop Chrome only — the splash relies on the
browser painting content above a stylesheet link in the body, so try an iPhone
before an event.

### Phase 3 — Save queue and offline

**3a (done): never lose a report, and keep working on a weak signal.**

1. **Outbox** (`static/js/outbox.js`). Tapping Save keeps the report on the phone
   (localStorage), shows "Saved ✓" and moves on. It is sent in the background and
   retried on page open, when the signal returns, when the phone is unlocked back
   onto the page, and every 15 seconds. The save routes answer these with a
   status code instead of a redirect (`X-Outbox` header). Saves are upserts on
   match + team + scout, so a retry can't duplicate.
2. **A badge in the header while anything is unsent.** A spinner and a count,
   next to the team name; no badge means everything on this phone has been sent,
   which is what a mentor checks before a phone leaves. Tapping it lists the
   reports and offers Send now. Robots whose reports are still on the phone are
   marked "Not sent yet" in the robot list and a match's teams. A full line
   appears only when someone must act: sign in again, another scout's reports
   are on the phone, or the server refused one ("show this to a mentor").
3. **Drafts** (`scout-fields.js`). The form is copied to the phone on every tap,
   so a reload or a wrong Back doesn't lose the counting. A report still in the
   outbox reopens in the form as it was saved.
4. **Service worker** (`templates/sw.js`, served at `/sw.js`). Static files are
   kept on the phone. Pages come from the network; if that takes over 3 seconds
   and the phone has a saved copy, the copy is shown with "Showing a saved copy
   from 10:42" while the fresh one downloads for next time. With no copy and no
   signal, `/offline` (sweating robot, retries by itself). Signing in or out, or
   changing team or event, clears the saved pages.

Checked in desktop Chrome by stopping the server mid-scouting: the save went
through to a saved copy of the next page, the waiting line appeared, and the
report arrived by itself once the server was back.

**What a phone cannot do:** send while locked or while ScoutPro isn't on screen
(iPhones have no background sending at all). The scout's only job is to have
ScoutPro open at some point with signal. Analytics → Scouting Gaps shows a
mentor which robots haven't arrived on the server.

**3b (done): scout any match with no signal at all.** Until now a page worked
offline only if this phone had opened it before, and each match and each robot
was its own page. Now two pages cover every match, and scouts pick a robot the
same way as before:

1. **The match list carries every match's teams** (`/scout/matches`, 3.9 KB for
   the demo event). Tapping a match shows its teams without a request:
   `/scout/matches#m<match id>`, drawn by `static/js/match-picker.js`. "Show
   completed" is a toggle on the page too.
2. **One match form for every robot** (`/scout/match-form`, 4.7 KB). Its address
   says which (`?match=<id>&number=<n>&team=<n>`); `scout-fields.js` completes
   the title, the save address and the outbox label from it. Saving is unchanged
   (same save address, same outbox), and returns to the match's teams.
3. **The phone gets both pages ahead of time.** Every page lists them in
   `<body data-keep-pages>`; the service worker fetches any it lacks, and again
   when its copy is over 5 minutes old. The form is shown from the phone's copy
   at once and refreshed for next time, so opening it never waits on the signal.
4. **An earlier report** by the same scout is fetched after the form opens
   (`…/report`) and filled in unless the scout has already started tapping. A
   draft or an unsent report on the phone comes first.
5. The old addresses (`/scout/match/<id>`, `/scout/match/<id>/team/<n>`) lead to
   the new ones.

Checked in desktop Chrome with the server stopped: from a saved match list,
picked a match and a robot never opened before, scouted and saved two robots,
and both reports arrived by themselves when the server came back.

**Limits:** "already scouted" counts and the completed-match list are as old as
the phone's copy of the match list (the saved-copy banner says how old). Matches
added to the schedule while a phone has no signal appear when it next gets one.

**3c (done): the same for robot scouting, without overwrites.** A robot's report
is shared: several scouts add to it. Saving used to replace the whole report
with whatever the form held, so an old copy of the form, an old draft, or two
scouts at once could wipe answers.

1. **Only what the scout touched is saved.** The robot form lists the fields it
   was touched in (`_changed`) and the server changes those and keeps the rest
   (`merge_form` in `web/games/fields.py`). Two scouts changing the same field
   still ends with the later one.
2. **One robot form for every team** (`/scout/robot-form?team=<n>`), kept on the
   phone with the robot list like the match pages. What is already known about
   the robot is fetched after the form opens and filled in under whatever the
   scout has touched. With no signal the form opens blank, which is now safe.
3. **Lists catch up on a slow signal.** When a saved copy of any page was shown
   because the fresh one took over 3 seconds, the page swaps to the fresh one
   when it arrives (not while a scouting form is open). So the dots showing
   which robots are scouted are current whenever there is any signal at all.

Checked in desktop Chrome: with the server stopped, a never-opened team's form
opened blank, two fields were changed and saved, and after the server returned
only those two had changed on a robot with a full report. With the robot list
slowed to 5 seconds, the saved copy appeared at 3 and was replaced once, with
the new robot marked scouted.

### Phase 4 — Server runtime and freshness (done)

1. **Outside data never holds a page up** (`web/providers/cached.py`). The first
   read of anything fetches it; after that a read answers at once from the last
   copy and, if that copy is out of date, a fresh one is fetched on a background
   thread for the next read. Timeouts are 3s to connect, 6s to answer.
2. **A source that can't be reached doesn't wipe what we had.** Adapters call
   `note_failure()` when a request fails, so the cache can tell "nothing there"
   from "couldn't ask". The last good copy stays, marked as failing, and the
   fetch is retried after 30 seconds.
3. **Freshness label.** Home and the match list say "Match schedule updated
   3 min ago", or "last updated 10:42 — can't reach FTCScout right now"
   (`freshness` in `components/waiting.html`).
4. **Team page** loads rank, past events and videos after it renders, the same
   way match prep does (`static/js/remote-summary.js`, `/teams/<n>/remote`).
5. **Server.** `Procfile` here runs gunicorn with two threaded workers. This was
   written for Heroku and is superseded: `main`'s Cloud Run `Procfile` (one
   worker, eight threads) already gives the threading and must be kept on merge.

**Not done:** lazy-loading the analytics table (it is 6.6 KB compressed now, so
not worth it) and checking the Heroku dyno type (see Open items).

## UX language

One vocabulary, used everywhere. Short, friendly, no jargon ("signal", not
"network"; "this phone", not "local storage").

| State | What the scout sees |
|---|---|
| Loading, < 4s | Progress bar only |
| Loading, 4–12s | Sweating robot + "Loading… " and a robotics pun about the slow signal |
| Loading, > 12s | "Not broken, just slow, like an old tank drive." (the ending varies) + Try again |
| Saved | "Saved ✓" (fades). Sending is silent |
| Not sent yet | Header badge: spinner and how many. Tap: the list, "They send by themselves while ScoutPro is open and there is signal." |
| Refused by the server | "Couldn't send: Team 123 in match 4. Nothing you did wrong — please show this to a mentor." |
| No signal, no saved copy | Sweating robot: "No signal right now. Nothing is broken, and anything you saved is safe on this phone." |
| Fresh data | "Match schedule updated just now" / "… 3 min ago" (small, under the banners) |
| Source unreachable | "Match schedule last updated 10:42 — can't reach FTCScout right now" |
| Saved copy | "Showing a saved copy from 10:42 — the signal is slow right now." + Try again |

Colours: green = safe/sent, amber = waiting/old, red only for something the
scout must act on.

## Decisions made

- **Refactor in place, not a rewrite.** Models, services, providers and game
  definitions are sound; the delivery layer and the legacy path are what change.
- **No SPA, no build step, no CSS framework.** Our own small stylesheet and the
  browser's built-in elements; `/styleguide` is the reference.
- **Waiting is allowed to be funny**, as long as it says the signal is slow and nothing is broken.
- **Rebuilt is history:** read-only in practice, kept viewable via a definition.

## Open items

- Hosting is now Cloud Run (see "To release" at the top); the Heroku notes in
  `docs/heroku-deploy.md` and `CLAUDE.md` describe the old setup.
- Phone/browser mix among scouts (iOS Safari limits background sync; the outbox
  must also flush on page open and on a timer — planned for, but worth knowing).
