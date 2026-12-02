# Phase 1 — Leagues and home teams

**Status: done** (migration `b7c1d2e3f4a5`, tested upgrade → downgrade → upgrade on SQLite and Postgres 16).

Notes from implementation:
- `flask seed` used to create the game as **"Reefscape"** and import the 2026 events under it, so prod's
  2026 events may be on a game named Reefscape. The migration only deletes Reefscape when no event or
  robot record references it; otherwise it prints a note and keeps it. If kept, rename it to Rebuilt in
  Admin → Games after deploying.
- The migration inserts FPROTO (FTC 39391) as a home team.
- `config.py` now names the psycopg2 driver explicitly: SQLAlchemy 2.1 (allowed by requirements.txt)
  defaults `postgresql://` to psycopg 3, which isn't installed.
- FTC event/team/match import is blocked with a message until the FTCScout adapter (plan 4);
  manual entry in Admin works for FTC now.

Today the app assumes exactly one team (FRC 9771), hard-coded in about 10 places, and
team numbers are unique across the whole DB. FRC and FTC team numbers overlap, so
both of those have to change before FTC data can enter the system.

## Outcome

- A scout opens the app, picks **FPRO** or **FPROTO**, then picks/creates their name.
- Everything they then see — events, matches, teams, analytics, match prep, admin —
  is scoped to that team's league.
- No `9771` literals remain outside seed data.
- Reefscape is gone.

## Model changes

| Model | Change |
|-------|--------|
| `Game` | Add `league` (`'frc'` \| `'ftc'`, not null). Existing rows → `'frc'`. |
| `Team` | Add `league` (not null, existing rows → `'frc'`). Replace unique(`number`) with unique(`league`, `number`). Add `is_home` (bool, default false); 9771 → true. |
| `User` | Drop `team_id`; usernames become globally unique. (All existing users are on 9771, so no conflicts.) The team is chosen per session. |
| `Event` | No column change. League = `event.game.league`. |

Keep `Team.tba_key` for now; plan 2 removes it.

`league` values live in one place: `web/leagues.py` with constants plus per-league facts
that aren't data-source specific (e.g. `ALLIANCE_SIZE = {'frc': 3, 'ftc': 2}`,
display names "FRC"/"FTC").

### Migration notes

- One Alembic migration. Existing data is all FRC, so backfill is a constant.
- SQLite needs `batch_alter_table` for the constraint swap; Postgres in prod is fine either way.
- Delete Reefscape: only if no events reference it. The migration should refuse
  (raise) rather than cascade-delete if it finds events; we'll handle that by hand.
- Test against a copy of the prod DB before deploying (`heroku pg:backups` → local restore).

## Session and "current team"

Replace `web/utils/current_team.py` with a small context helper:

```python
current_team()        # Team (home team chosen at login) or None
current_league()      # current_team().league
```

- Session stores `team_id` (home team) and `user_id`, set independently.
- `login_required` also requires a home team; missing team → team picker.
- Expose `current_team` to Jinja via a context processor so templates stop
  hard-coding "Team 9771".

## Login flow

1. `/login` → team picker: buttons for each `Team.is_home` (FPRO, FPROTO).
   Skip the step if only one home team exists.
2. → name picker / create (existing UI, now global user list).
3. → event picker, filtered to the team's league.

The remembered cookie stores both user and team so returning scouts land where they were.
Add a "switch team" link in the nav (clears event from session).

## Scoping by league

Every lookup of a team **by number** must also filter by league. Add one helper
and route all lookups through it:

```python
TeamService.get_by_number(league, number)
TeamService.get_by_numbers(league, numbers)   # preserves input order
```

Call sites to convert (from a grep of `Team.query.filter_by(number=` / `Team.number.in_`):

- `web/routes/scouting.py` — robot input/save, match teams, match save
- `web/routes/matches.py` — `_resolve_teams`
- `web/routes/teams.py` — search, detail
- `web/services/analytics_service.py` — `get_unscouted_matches`
- `web/services/admin_service.py` — add/link/unlink team
- `web/services/import_service.py` — team upsert
- `web/services/user_service.py` — goes away (users no longer per-team)

Event lists (`main.select_event`, admin events, admin sync) filter on
`Event.game.has(league=current_league())`. Game lists filter by league too.

Route guards: any route that takes an `event_id`/`match_id` must check that the
record's league matches the session's. One helper, `ensure_league(event)` →
404 on mismatch.

## Remove hard-coded 9771

| Location | Replace with |
|----------|--------------|
| `web/routes/matches.py` `OUR_TEAM` | `current_team().number` |
| `templates/matches/prep_detail.html` `is_us` | compare to `current_team` |
| `templates/matches/prep_list.html` (×2) | `current_team.number` |
| `templates/base.html` nav | `current_team.name` + number |
| `templates/login.html` "FRC Team 9771 Scouting" | generic, or league of chosen team |
| `templates/admin/tba_sync.html` default team | `current_team.number` |
| `web/routes/admin.py` `or 9771` | `current_team().number` |
| `web/services/user_service.py` | removed (see above) |
| `web/commands.py`, `seed_data.py` | stay, but seed FPROTO too (number TBD) |
| `PriorityService` callers | already take `team_number`; pass current team's |

## Alliance size

Admin match create/edit renders `ALLIANCE_SIZE[league]` inputs per alliance
instead of fixed `red1..3`/`blue1..3`; the route reads `red1..N`.

## Seed / commands

- `seed_data.py`: seed FPRO (frc 9771, home) and FPROTO (ftc ????, home); seed game
  `Rebuilt` (frc). Drop Reefscape from `GAMES`.
- `web/commands.py`: update `seed` and fake-data commands (they reference Reefscape).
- Update CLAUDE.md: "All v1 users auto-associated with team 9771" → new login model.

## Tests

- Fixture: two home teams in different leagues, plus an FRC and FTC team sharing a number.
- Login picks team → event list shows only that league's events.
- Team lookup by number returns the correct league's team when numbers collide.
- Visiting an event/match of the other league → 404.
- Admin match form renders 3 or 2 slots by league.
- Existing tests: replace `Reefscape` fixtures with `Rebuilt`; drop `team_id` on users.

## Out of scope

- Per-team admin permissions (anyone logged in can still use admin, as today).
- Two home teams in the same league. If that ever happens, add `Event.home_team_id`.
