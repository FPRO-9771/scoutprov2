# FTC live data (match schedule and rankings)

**Status:** released 2026-12-07 (Cloud Run revision `scoutpro-00006-nwt`), with
`FTC_API_USERNAME` and `FTC_API_TOKEN` set on the live site. Checked in a browser
against the live Pellston data: ranks show on team pages, and the schedule sync
attached FIRST's match keys to the 47 hand-entered matches without changing them.
**Deadline:** before the next event, about 2026-12-12.

## What happened at Pellston (found 2026-12-06)

- FTCScout, then our only FTC source, was hours behind for events worldwide on
  2026-12-05: it took in new data in a few bursts (about 14:25, 17:25, 20:00,
  23:25 and 00:20 UTC) instead of every few minutes. Sampled events from that
  day ran 1 to 8 hours behind; on 11-14, 11-21 and 12-06 the lag was 3–9 minutes.
- Every Pellston match on FTCScout was created at 00:22 UTC on 12-06, after the
  last final. Sync Matches had nothing to import all day, and rankings (which
  FTCScout derives from matches) had nothing to show.
- At least one event's complete results were on FIRST's API five hours before
  FTCScout had them, so the stall was at least partly FTCScout's. Whether FIRST
  had Pellston live cannot be told after the fact.
- Our code did what it was written to do. What it lacked: a second source, a
  schedule sync that doesn't need a button, and fresher rankings.

## What was built

- `web/providers/ftcevents.py`: FIRST's own FTC Events API (what FTCScout reads
  from). Same `season:CODE` event keys and the same match keys as the FTCScout
  adapter, so existing events and matches carry over.
- `web/providers/fallback.py`: FTC reads go to FIRST first and to FTCScout when
  FIRST has nothing or can't be reached (`ftc_source()` in `web/providers/__init__.py`).
- `ImportService.sync_schedule`: the home page and the match list bring the
  schedule in from the cached copy whenever it appears or changes. Sync Matches
  still works. Matches entered by hand are matched up by number, not duplicated.
- Rankings count as fresh for 2 minutes instead of 5.
- Fixtures in `tests/fixtures/ftcevents/` (recorder: `tests/fixtures/record_ftcevents.py`).

## Still open

- Next event is Midland, `2026:USMINWCMP` (2026-12-10 to 12). FPROTO was not on
  its team list on 2026-12-07, though FIRST's advancement list for Pellston has
  it advancing there (slot 6). Once listed: Admin → Data Sync with that key.
- A team's rank list shows "#?" for an event that hasn't started.
- An "updated … ago" label on rankings, like the schedule has.
- A way to paste in a schedule by hand if no source has it.

The rest of this file is the brief as first written, before the investigation.

## What was reported

At Pellston, on the old version of ScoutPro:

- The match schedule could not be brought in from the data provider.
- Rankings did not seem to be real-time.
- "etc." — the coach saw other FTC data gaps; ask for specifics.

Nothing here has been investigated yet. Everything under "Not yet known" and
"Ideas" is unverified.

## How the app gets this data today

- **Match schedule.** `Match` rows only exist after someone presses Admin → Data
  Sync → Sync Matches (`ImportService.import_event_matches`, which reads the
  provider uncached and upserts qualification matches). Nothing re-syncs on its
  own. The scouting pages list the `Match` rows in our database.
- **Played / next match / match times.** `PriorityService` reads
  `get_event_matches` through the cache (fresh for 60 seconds).
- **Rankings.** `get_event_rankings` through the cache (fresh for 5 minutes),
  shown on match prep and the team page.
- **Source.** `web/providers/ftcscout.py`: FTCScout REST (`api.ftcscout.org/rest/v1`)
  plus one GraphQL query for team names. Event keys are `season:CODE`; Pellston
  is `2026:USMIPEQ`. After a timeout, every FTCScout call returns empty for 30
  seconds. See "As built" in `04-ftcscout-adapter.md`.
- **On `frame-rebuild` (not released):** the cache keeps its last good copy when
  FTCScout can't be reached, refreshes in the background, and the home page says
  how old the schedule is. That makes outages visible; it does not make FTCScout
  have data it lacks.

## Not yet known

- Whether FTCScout itself had Pellston's schedule and rankings during the event,
  and how far behind the field it was. FTCScout is a third party that takes its
  data from FIRST.
- What Sync Matches reported when pressed (nothing new, or no answer).
- Whether the stall pause (30 seconds of empty answers) was involved.

## First steps

1. Ask the coach what was tried, when, and what the page said.
2. Read-only: ask FTCScout now for `2026:USMIPEQ` matches and rankings. If it has
   them after the fact, the problem was timing or our code; if not, the source.
3. If log access allows, read the live site's logs for 2026-12-05 for
   `FTCScout` warnings.
4. Find out when the next event's schedule is expected to be published, and
   whether FTCScout has that event yet.

## Ideas to weigh once the cause is known

- A second FTC adapter on FIRST's own FTC Events API (needs an API key from
  FIRST). The provider interface makes this one new file plus a line in
  `ADAPTERS`; confirm its endpoints and limits from its documentation first.
- Re-sync the schedule on its own while an event is on, instead of a button.
- A quick way to enter or paste a schedule by hand when no source has it
  (Admin → Matches already allows editing one match at a time).
- Shorter freshness for rankings, and a freshness label on them.

## Constraints

- Tests never hit the network: record new payloads into `tests/fixtures/`.
- During an event, no deploys, restarts or database restores on the live site,
  and confirm before any write to production.
