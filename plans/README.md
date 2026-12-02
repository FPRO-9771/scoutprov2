# Multi-League ScoutPro (FRC + FTC)

Goal: one ScoutPro app that serves both **FPRO** (FRC 9771) and **FPROTO** (FTC),
where adding next season's game is "write one game definition, register it, done."

## Phases

Each phase is its own PR. FRC Rebuilt must keep working after every phase.

| # | Plan | Size | Depends on | Status |
|---|------|------|------------|--------|
| 1 | [Leagues and home teams](01-leagues-and-home-teams.md) | M | — | Done — needs prod deploy |
| 2 | [Data providers and adapters](02-providers-and-adapters.md) | M | 1 | Not started |
| 3 | [Game registry and input library](03-game-registry-and-input-library.md) | L | 1 | Not started |
| 4 | [FTCScout adapter](04-ftcscout-adapter.md) | S–M | 2 | Not started |
| 5 | [BioBuzz game definition](05-biobuzz.md) | S | 3, 4 | Blocked on scouting notes |

Phase 1 comes first because "which team am I, which league is this" is the
foundation the other phases read from. Phases 2 and 3 are independent of each
other and can go in either order.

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

- BioBuzz scouting notes (team/robot scouting + match scouting) — coach is writing these.
- Prod: check whether the 2026 events are attached to a game named "Reefscape" (see plan 1).
- Network access to `api.ftcscout.org` from the dev environment (needed in phase 4).
