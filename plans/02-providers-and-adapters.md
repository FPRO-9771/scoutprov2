# Phase 2 — Data providers and adapters

Services currently call `TBAService` directly and read raw TBA JSON fields
(`team_keys`, `actual_time`, `winning_alliance`, `predicted_time`, `videos`, …)
throughout `import_service`, `team_summary_service`, `priority_service` and the
match-prep route. This phase moves all of that behind a provider interface with
canonical data shapes.

**Rule:** outside `web/providers/`, nothing knows which API is in use.

## Layout

```
web/providers/
  __init__.py      # get_provider(league) -> MatchDataProvider
  base.py          # canonical dataclasses + MatchDataProvider ABC
  cached.py        # CachedProvider: wraps any provider with CacheService
  tba.py           # TBAAdapter (logic moved from web/services/tba_service.py)
  ftcscout.py      # phase 4
```

`get_provider(league)` returns the adapter wrapped in `CachedProvider`. The
league → adapter map is the only place the choice is made.

## Canonical shapes (`base.py`)

```python
@dataclass
class ExtEvent:
    key: str                 # adapter-defined, opaque to the app
    name: str
    short_name: str | None
    city: str | None
    state_prov: str | None
    start_date: date | None
    end_date: date | None

@dataclass
class ExtTeam:
    number: int
    name: str | None         # nickname

@dataclass
class ExtVideo:
    url: str                 # full watch URL (adapter builds it)
    label: str | None

@dataclass
class ExtMatch:
    key: str                 # adapter-defined, unique per event
    level: str               # 'qual' | 'playoff' | 'final' ... (canonical)
    level_raw: str           # adapter's own level code (e.g. TBA 'qm','sf','f')
    set_number: int | None
    number: int
    red: list[int]
    blue: list[int]
    completed: bool
    scheduled_time: int | None   # unix seconds; best prediction available
    actual_time: int | None
    videos: list[ExtVideo]
    label: str               # human label, e.g. "Qual 12", "SF 2-1"

@dataclass
class ExtTeamEventStatus:
    event: ExtEvent
    rank: int | None
```

### Provider interface

```python
class MatchDataProvider(ABC):
    league: str
    display_name: str            # "The Blue Alliance" / "FTCScout"
    supports_videos: bool

    def team_url(self, number) -> str
    def get_event(self, event_key) -> ExtEvent | None
    def get_team_events(self, team_number, season) -> list[ExtEvent]
    def get_event_teams(self, event_key) -> list[ExtTeam]
    def get_event_matches(self, event_key) -> list[ExtMatch]
    def get_event_rankings(self, event_key) -> dict[int, int]       # team number -> rank
    def get_team_event_statuses(self, team_number, season) -> list[ExtTeamEventStatus]
    def get_team_event_matches(self, team_number, event_key) -> list[ExtMatch]
    def season_for_event(self, event_key) -> int | None
```

All methods return empty values (`None`/`[]`/`{}`) on failure, logging a warning —
the same contract `TBAService._request` has today, so callers don't need try/except.

## TBA data inventory — nothing may be lost

Every TBA field the app reads today, and where it lands canonically:

| TBA endpoint | Fields used today | Used by | Canonical |
|---|---|---|---|
| `/event/{key}` | `name`, `city`, `state_prov`, `start_date` | `import_event` | `ExtEvent` |
| `/team/{key}/events/{year}` | `key`, `name`, `short_name`, `city`, `state_prov`, `start_date` | `import_team_events`, past events, videos | `ExtEvent` |
| `/event/{key}/teams` | `team_number`, `nickname`, `key` | `import_event_teams` | `ExtTeam` (key derived) |
| `/event/{key}/matches` | `match_number`, `comp_level`, `set_number`, `key`, `alliances.*.team_keys` | `import_event_matches` | `ExtMatch` |
| same | `actual_time`, `winning_alliance` | `PriorityService` "completed" | `ExtMatch.completed`, `actual_time` |
| same | `predicted_time`, `time` | `PriorityService` next-match time | `ExtMatch.scheduled_time` |
| `/event/{key}/rankings` | `rankings[].team_key`, `.rank` | current rank | `get_event_rankings` |
| `/team/{key}/event/{key}/status` | `qual.ranking.rank` | past-event ranks | `ExtTeamEventStatus.rank` |
| `/team/{key}/event/{key}/matches` | `videos[type=youtube].key`, `actual_time`, `time`, `comp_level`, `match_number`, `set_number` | match-prep videos | `ExtMatch.videos`, `label` |
| — | team link `thebluealliance.com/team/N` | team summary card | `provider.team_url(N)` |

Fields added to canonical shapes that TBA has but we don't use yet: `end_date`,
`short_name` on imported events, `level` for playoff matches. Cheap to carry, useful later.

**Parity check:** before refactoring, capture current outputs of
`TeamSummaryService.build_tba`, `PriorityService.get_next_match`/`get_priority_teams`,
and the import functions against recorded TBA fixtures. After refactoring, the same
fixtures must produce identical results. These become permanent tests.

## Column renames (one migration)

| Old | New |
|-----|-----|
| `events.tba_event_key` | `events.external_key` |
| `matches.tba_match_key` | `matches.external_key` |
| `teams.tba_key` | dropped — adapters build team keys from `number` |

Uniqueness: `external_key` unique per league in practice; TBA keys (`2026mitvc`) and
FTCScout keys (`2026:USMIFTCQ`) can't collide, so a plain unique constraint is fine.

## Service changes

- `import_service.py` — call `get_provider(event.game.league)`; consume `ExtEvent/ExtTeam/ExtMatch`.
  Still imports only `level == 'qual'`.
- `team_summary_service.py` — `build_remote(team, event)` (rename of `build_tba`):
  rank, past events, and videos only if `provider.supports_videos`.
  Move `_comp_level_order` / `_match_label` into the TBA adapter.
- `priority_service.py` — use `ExtMatch.completed` and `scheduled_time`; drop raw-field reads.
  Cache TTL stays 60s (pass through `CachedProvider`).
- `web/routes/matches.py` — `prep_tba` → `prep_remote`; JSON payload unchanged.
- `web/services/tba_service.py` — deleted after its logic moves into `providers/tba.py`.

## UI changes

- Loading banner text: `"Loading rankings{% if videos %} & videos{% endif %} from {{ provider.display_name }}…"`.
- TBA button on team card → `provider.team_url(team.number)`, labelled with a short provider name.
- Videos button rendered only if `provider.supports_videos` (no league checks in templates).
- Admin "TBA Sync" → "Data Sync"; route `/admin/tba` → `/admin/sync`.
- Admin event form field "TBA event key" → "External event key", with a hint per league.

Expose the provider to templates via the context processor from phase 1
(`provider = get_provider(current_league())`).

## Tests

- `tests/fixtures/tba/*.json` — recorded payloads for each endpoint above.
- `test_tba_adapter.py` — each method maps fixtures to the expected canonical objects
  (including `completed`, `scheduled_time`, labels, videos).
- Parity tests described above.
- A fake in-memory provider for service/route tests so they never hit HTTP.
- Port the existing `test_tba_service.py` cases.
