# Phase 3 — Game registry and input library

**Stream:** game (see [README](README.md#work-streams)). **Status:** not started.

## Starting point (after phase 1)

- `Game.league` exists; `GameDefinition.league` must match it. Admin game pages
  are already scoped to `current_league()` (`_league_games()`, `_get_game_or_404()`
  in `web/routes/admin.py`).
- Reefscape is gone (or kept only if prod data references it — see plan 1), so
  Rebuilt is the only definition needed for the port.
- Robot and match scouting routes already resolve teams/matches by league via
  `get_team_or_404` / `get_match_or_404`.
- Shared files with the data stream are listed in the README — in
  `_team_summary.html` and `prep_detail.html`, only change the local scouting
  parts (bars, badges, alliance summary).

The scouting fields for Rebuilt (fuel, climb, defense, drive/shooter/intake) are
hard-coded in about 10 places. This phase moves them into a game definition
built from a shared library of input widgets, so a new game is one file plus a
registry entry.

## Outcome

Adding a game:

1. Write `web/games/<key>.py` declaring robot fields, match fields by phase, and
   which metrics appear on summaries and dashboards.
2. Add it to `web/games/registry.py`.
3. In admin, create a Game row and pick the definition from a dropdown.

No template, route, service or JS edits required for a typical game.

## Input library

Jinja macros in `templates/components/inputs.html`, one JS module
`static/js/inputs.js` that wires up any widget by `data-widget` attribute.
Each widget is also a Python class in `web/games/fields.py` that knows how to
**render** (which macro), **parse** (form string → stored value), and
**summarize** (whether it's numeric, its max, how to average it).

| Widget | Stored value | Today's uses | Notes |
|--------|--------------|--------------|-------|
| `Choice(key, label, options)` | str | drive system, shooter, robot climb | options = list of `(value, label)` |
| `YesNo(key, label)` | bool | ground intake | |
| `Levels(key, label, max, prefix='L')` | int 0..max | auton/teleop climb | 0 shown as "X" |
| `Rated(key, label, max, explainers=None, icon=None, color=...)` | int 0..max | fuel (1–5 balls), defense (1–3 muscle) | two-stage: did/didn't → 1..N. Merges today's duplicated fuel/defense JS. |
| `Counter(key, label, min=0, max=None)` | int | — | +/– stepper; likely needed for FTC piece counts |
| `Notes(key, label)` | str | — | free text; optional |

**Adding a widget later:** one macro, one Python class (render/parse/summarize),
and a handler in `inputs.js` if it's interactive. Nothing else changes, and every
existing game keeps working.

Widgets render the existing look exactly (same Bootstrap classes, ball-dots,
muscle icons) so Rebuilt looks identical after the port.

## Game definition

```python
# web/games/rebuilt_2026.py
from web.games.fields import Choice, YesNo, Levels, Rated
from web.games.definition import GameDefinition, Metric

FUEL_EXPLAINERS = {1: 'Very few balls scored', 2: 'Scored some, but not impressive',
                   3: 'Decent — maybe around 100', 4: 'Really good shooting',
                   5: 'Overwhelming scoring volume'}

REBUILT_2026 = GameDefinition(
    key='rebuilt_2026',
    name='Rebuilt',
    league='frc',
    season=2026,
    robot_fields=[
        Choice('drive_system', 'Drive System', [('tank', 'Tank'), ('swerve', 'Swerve')]),
        YesNo('ground_intake', 'Ground Intake'),
        Choice('shooter_system', 'Shooter System', [('fixed', 'Fixed'), ('turret', 'Turret')]),
        Choice('climb', 'Climb', [('none', 'None'), ('L1', 'L1'), ('L2', 'L2'), ('L3', 'L3')]),
    ],
    match_phases=[
        ('Auton', [
            Rated('auton_balls', 'Fuel Scored', 5, explainers=FUEL_EXPLAINERS, icon='ball'),
            Levels('auton_climb', 'Climb', 3),
        ]),
        ('Teleop', [
            Rated('teleop_balls', 'Fuel Scored', 5, explainers=FUEL_EXPLAINERS, icon='ball'),
            Rated('teleop_defense', 'Defense', 3, icon='muscle', mode_labels=('Defended', "Didn't Defend")),
            Levels('teleop_climb', 'Climb', 3),
        ]),
    ],
    # What summaries/dashboards show. Keys refer to match fields above.
    summary_groups=[
        ('Auton',  [Metric('auton_balls', 'Fuel'), Metric('auton_climb', 'Climb')]),
        ('Teleop', [Metric('teleop_balls', 'Fuel'), Metric('teleop_climb', 'Climb')]),
    ],
    frequency_metric=Metric('teleop_defense', 'Defense'),   # shows Freq.% + Str.
    dashboard_columns=['auton_balls', 'teleop_balls', 'teleop_defense'],
    confidence_fields=['auton_balls', 'teleop_balls', 'teleop_defense'],
    headline_metric='teleop_balls',                        # alliance bar in match prep
)
```

Field keys are the same as today's stored JSON keys → **existing Rebuilt outcomes
and robot records need no migration.**

`GameDefinition` validates itself at import time (unique keys, metric keys exist,
league valid) so a typo fails at startup/test time, not mid-competition.

## Registry and DB link

```python
# web/games/registry.py
GAMES = {d.key: d for d in [REBUILT_2026]}
def get_definition(key) -> GameDefinition
```

- `Game` gains `definition_key` (string, not null). Migration sets Rebuilt → `'rebuilt_2026'`.
- `Game.definition` property → registry lookup.
- `Game.league` (added in phase 1) must equal `definition.league`; admin enforces it.
- Drop `Game.score_config` and the JSON textarea in `templates/admin/games.html`;
  replace with a dropdown of registry entries (filtered by current league).

## What becomes generic

| Today | After |
|-------|-------|
| `templates/scouting/robot_input.html` hard-coded cards | loop `definition.robot_fields` → widget macro |
| `templates/scouting/match_input.html` tabs + macros | tabs from `match_phases`, widgets from library |
| `static/js/match-scouting.js` fuel + defense blocks | `static/js/inputs.js` generic |
| `routes/scouting.py` `robot_save` / `match_save` dicts | `definition.parse_robot(form)` / `parse_match(form)` |
| `AnalyticsService.FIELDS` / `CONFIDENCE_FIELDS` | from definition (numeric match fields / `confidence_fields`) |
| `get_team_match_summary` defense block | from `frequency_metric` |
| `_team_summary.html` bars + robot badges | loop `summary_groups`; badges from robot fields |
| `alliance_fuel_summary` macro | `alliance_summary(headline_metric)` |
| `analytics/dashboard.html` 3 fixed columns | loop `dashboard_columns` (labels + thresholds from field) |
| `teams/detail.html` 5 fixed columns | loop all numeric match fields |
| `commands.py` fake data | each widget generates a random valid value |

Color thresholds on the dashboard (green ≥3, red ≤1 for 1–5 ratings) become a
widget default based on `max`, overridable per field.

## Escape hatch

If a game needs something bespoke, a definition may set
`match_template='games/<key>/match.html'` (or per-phase partials). Default is the
generic template. Use only when the library genuinely can't express it — and
prefer adding a widget.

## Verification

- Screenshot the robot form, match form (both tabs), team summary, match prep,
  dashboard and team detail **before** the refactor with seeded fake data;
  re-screenshot after and compare. They should match.
- Submit forms before/after with the same clicks → identical stored JSON.

## Tests

- Each widget: parse valid/invalid/empty values.
- Every registered definition: validates, renders both forms without error,
  round-trips a fake submission through parse → analytics.
- Analytics outputs for Rebuilt identical to pre-refactor on the same fixture data.
