# Plans

**Current work (2026-12-06), both due before the next event (about 2026-12-12):**

1. [Frame rebuild](frame-rebuild.md) — all phases built, merged to `main` and
   released (2026-12-07). Its "Where this stands" section has what is left to check.
2. [FTC live data](06-ftc-live-data.md) — match schedule and rankings did not
   come through at Pellston. Cause found, fix built and released (2026-12-07).

The rest of this file is the earlier multi-league plan, which is done.

# Multi-League ScoutPro (FRC + FTC)

Goal: one ScoutPro app that serves both **FPRO** (FRC 9771) and **FPROTO** (FTC),
where adding next season's game is "write one game definition, register it, done."

## Phases

Each phase is its own PR. FRC Rebuilt must keep working after every phase.

| # | Plan | Size | Depends on | Status |
|---|------|------|------------|--------|
| 1 | [Leagues and home teams](01-leagues-and-home-teams.md) | M | — | Done (not deployed) |
| 2 | [Data providers and adapters](02-providers-and-adapters.md) | M | 1 | Done (not deployed) |
| 3 | [Game registry and input library](03-game-registry-and-input-library.md) | L | 1 | Next — game stream |
| 4 | [FTCScout adapter](04-ftcscout-adapter.md) | S–M | 2 | Done (not deployed) |
| 5 | [BioBuzz game definition](05-biobuzz.md) | S | 3, 4 | Waiting on scouting notes |

Phase 1 came first because "which team am I, which league is this" is the
foundation the other phases read from.

**No deploys until all phases are done.** Everything stays on branches; the
production deploy happens once, at the end (see "Deploying" below).

## Work streams

After phase 1 the work splits into two streams that can run in parallel
(separate Claude sessions):

| Stream | Phases | Touches |
|--------|--------|---------|
| **Data** | 2 → 4 | `web/providers/` (new), `import_service`, `priority_service`, the remote half of `team_summary_service`, match-prep lazy loading, admin sync, `events`/`matches`/`teams` key columns |
| **Game** | 3 → 5 | `web/games/` (new), scouting forms + JS, analytics, the local half of `team_summary_service`, dashboard, team detail, `games` table |

### Branches

- Base: `claude/loving-mayer-oygo8f` (has phases 1 and these plans).
- Data stream: `claude/gracious-cerf-3wlhwb` (base + phase 2).
- Each stream works on its own branch cut from the base and merges the base
  in (not rebase) when it needs the other stream's work.
- Each phase's final step is updating its plan file's status and this table.

### Shared files — coordinate

Both streams edit these; keep edits to your half, and expect a small merge:

| File | Data stream owns | Game stream owns |
|------|------------------|------------------|
| `templates/_team_summary.html` | rank/past-events table, Videos button, external team link | scouting bars, robot badges, `alliance_*_summary` macro |
| `templates/matches/prep_detail.html` | loading banner + lazy-load script | alliance summary call, team card body |
| `web/services/team_summary_service.py` | `build_tba` → `build_remote` and helpers | `build_local` |
| `web/routes/admin.py` | sync routes, event key field, `_tba_available()` (delete it) | games routes (definition dropdown) |
| `web/commands.py` | `seed`, `import-matches` | `seed-demo` fake scouting data |
| `migrations/versions/` | its own migration | its own migration |

**Migrations:** both streams add one. Whichever merges second must re-point its
`down_revision` at the other's revision (check with `flask db heads` — there
must be exactly one head) and re-run the upgrade/downgrade test from phase 1.

## Environment needs

| Need | For | How |
|------|-----|-----|
| TBA API key | Re-recording the TBA fixtures (`tests/fixtures/record_tba.py`) | Saved as a network secret for `www.thebluealliance.com` on the `scoutprov2` cloud environment; run the recorder there with `TBA_API_KEY=proxy-injected` |
| `www.thebluealliance.com` reachable | Phase 2 | Comes with the saved key |
| `api.ftcscout.org` reachable | Phase 4: confirm field names, record fixtures | Environment network allowlist (Claude proposes the change) |

Recorded API responses go in `tests/fixtures/` so tests never hit the network.

## Deploying (once, at the end)

1. Copy the live database to `backups/` and deploy the merged branch: see "Releasing" in
   `docs/deploy.md` (migrations run on startup)
3. If the phase-1 migration printed "kept game Reefscape", rename it to Rebuilt in Admin → Games
   (or merge it, if both exist — see plan 1).
4. Smoke test: log in as FPRO → a 2026 event → match prep shows rankings/videos;
   log in as FPROTO → an FTC event imported from FTCScout.

## Decisions made

- **One app, not a fork.** FRC and FTC share one deployment and database.
- **League lives on Game** (`frc` / `ftc`). An event's league is `event.game.league`.
- **Login: pick a team, then a name.** Users aren't tied to a team; one person
  can scout for both FPRO and FPROTO. Once a team is picked, the
  session sees only that team's league: events, matches, games, analytics, admin.
- **Provider/adapter for external data.** Services use canonical data shapes only;
  everything specific to The Blue Alliance or FTCScout lives in its adapter. No TBA
  data the app uses today may be lost (see the inventory in plan 2).
- **Game registry in code.** Each game is a Python definition built from a shared
  input-widget library; DB `Game` rows point to it by `definition_key`.
  The unused `score_config` JSON column goes away.
- **FTC data source: FTCScout REST API** (`api.ftcscout.org/rest/v1`, no API key).
- **Reefscape is dropped.**

## Open items

- BioBuzz scouting notes (a: team/robot scouting, b: match scouting) — coach is writing these.
- Prod: check whether the 2026 events are attached to a game named "Reefscape" (see plan 1).
