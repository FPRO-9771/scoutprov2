# Phase 4 — FTCScout adapter

**Stream:** data, after phase 2. **Status:** done (not deployed), except the admin event search box.

## As built

Where the result differs from the plan below, or adds to it:

- **`main` was merged in first** (BioBuzz forms, analytics and scoring guide had
  landed there). The leagues migration `b7c1d2e3f4a5` now follows main's
  `c4e8a1b63f20`, so there is one head, and it marks the BioBuzz game as FTC.
- **Answers to "verify against live responses":**
  1. The REST event-teams list has no team names, so `get_event_teams` makes one
     GraphQL request for numbers and names, and falls back to the REST list
     (numbers only) if GraphQL fails.
  2. `tournamentLevel` is `Quals`, `Semis`, `Finals` or `DoubleElim`.
  3. Rank is `stats.rank`; `stats` is `null` until the team has played.
  4. `hasBeenPlayed`; `scheduledStartTime` / `actualStartTime` are ISO strings.
  5. Quals are `id` 1..N. A playoff `id` packs series and game (`21001` = series 1,
     game 1); there is no separate match number.
- **`/teams/:number/events/:season` has no event details** (code and stats only),
  so team events cost one more request per event. Results are cached.
- **Stalls:** the API sometimes stops answering for most of a minute (it did
  during the first local import and again on the first production sync, which
  hit Heroku's 30-second limit). Timeouts are short (3s connect, 6s read), a
  timed-out request gets one retry, and after that every FTCScout call returns
  empty at once for 30 seconds. Sync Teams / Sync Matches now say what they
  did, since "nothing new" and "no answer" otherwise look the same.
- **`team_required`** (`web/auth.py`): the admin index, games, events and sync
  pages no longer need a selected event. Without this a league with no events
  could never import its first one. The empty event picker links to the import page.
- **Not built:** the season + search box on the admin import form. "Import Team
  Events" covers FPROTO's events; any other event can be added by key
  (`2026:CODE`) on the admin Events page.
- Fixtures: `tests/fixtures/ftcscout/` (re-record with `tests/fixtures/record_ftcscout.py`),
  replayed by `tests/ftcscout_fixtures.py`.

## Starting point

- Phase 2 gives the provider interface, `get_provider(league)`, the cache
  wrapper and the provider-aware admin sync page. This phase is mostly
  `web/providers/ftcscout.py` + fixtures + tests, registered for `FTC`.
- FTC teams: `league='ftc'`, no `tba_key` (column dropped in phase 2).
- FTC alliances have 2 teams (`get_league('ftc').alliance_size`).
- FPROTO is FTC **39391**; BioBuzz is season **2026**. Use one of FPROTO's
  2026 events for realistic fixtures.

Implement `MatchDataProvider` (plan 2) for FTC using the FTCScout REST API.

- Base URL: `https://api.ftcscout.org/rest/v1`
- No auth headers. Don't abuse it; our cache layer keeps calls low.
- Season is a year number: **BioBuzz = 2026**.
- Docs: https://ftcscout.org/api/rest (GraphQL at `api.ftcscout.org/graphql` if needed)

## Can it populate an event and all its matches? Yes.

| Need | Route |
|------|-------|
| Find an event (admin search box) | `/events/search/:season?searchText=…&limit=…` |
| Event details | `/events/:season/:code` |
| Teams at the event (+ per-event stats, incl. rank) | `/events/:season/:code/teams` |
| Full match schedule with alliances, scores, played status | `/events/:season/:code/matches` |
| Our season's events (bulk import) | `/teams/:number/events/:season` |
| Past events + rank for match prep | `/teams/:number/events/:season` (`stats`) |
| Team name lookup | `/teams/:number` |

As with TBA, matches appear once the event publishes its schedule; until then
the admin manual match entry still works.

## Mapping to canonical shapes

| Canonical | FTCScout |
|-----------|----------|
| `ExtEvent.key` | `f"{season}:{code}"` — adapter splits it back |
| `ExtEvent` name/city/state/dates | `Event` scalar fields |
| `ExtTeam` | `TeamEventParticipation.teamNumber` (+ name — see verify #1) |
| `ExtMatch.red/blue` | `Match.teams[]` grouped by alliance, ordered by station |
| `ExtMatch.level` | `tournamentLevel` → `'qual'` / `'playoff'` / … |
| `ExtMatch.completed` | `hasBeenPlayed` (verify) |
| `ExtMatch.scheduled_time` / `actual_time` | `scheduledStartTime` / `actualStartTime` (verify) |
| `ExtMatch.videos` | always `[]` |
| `get_event_rankings` | `/events/:season/:code/teams` → `stats.rank` (verify) |
| `ExtTeamEventStatus` | `/teams/:number/events/:season` → event + `stats.rank` |
| `team_url(n)` | `https://ftcscout.org/teams/{n}` |
| `supports_videos` | `False` |
| `display_name` | `"FTCScout"` |

## Verify against live responses first

The docs give the GraphQL types but not field names. Before coding:

1. Does `TeamEventParticipation` include the team name? If not, the event-teams import
   calls `/teams/:number` per team (~30 calls once per event; names are stored), or
   one GraphQL query instead.
2. `tournamentLevel` values (to filter quals).
3. Where rank sits in `stats`, and its name before the event starts.
4. Exact played-flag and timestamp field names / formats (ISO string vs epoch).
5. How FTC match numbers relate across levels (quals numbered 1..N?).

Needs network access to `api.ftcscout.org` from the dev environment.
Save real responses as `tests/fixtures/ftcscout/*.json`.

## Admin UX

- The event import form becomes provider-aware. For FTC: season (default current) + a
  search box hitting `/events/search/:season`, returning code + name to pick from —
  nicer than typing keys.
- "Import my team's events" works for both leagues via `get_team_events`.

## Tests

- `test_ftcscout_adapter.py` mapping each fixture → canonical objects.
- Event import end-to-end with the FTC adapter against fixtures: event, teams, quals
  matches with 2-team alliances.
- Priority service works with FTC canonical matches (completed / scheduled_time).
