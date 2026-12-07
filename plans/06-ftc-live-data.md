# FTC live data (match schedule and rankings)

**Status:** not started. Reported after the Pellston FTC qualifier (2026-12-05).
**Deadline:** before the next event, about 2026-12-12.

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
