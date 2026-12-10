# ScoutPro

Mobile-first scouting app for FPRO Robotics: FRC team 9771 (FPRO) and FTC team 39391 (FPROTO).

## Stack
- Flask + SQLAlchemy + Flask-Migrate
- No CSS or JS framework: one stylesheet (`static/css/app.css`) and small plain scripts, mobile-first
- Google Cloud Run, SQLite saved to a Cloud Storage bucket (plain SQLite file in dev). Hosting and releasing: `docs/deploy.md`
- External event/match data through providers (`web/providers/`): The Blue Alliance for FRC; FIRST's FTC Events API for FTC, with FTCScout behind it

## Project Structure
- `app.py` — entry point, creates app via factory
- `config.py` — environment-based configuration
- `web/` — application package
  - `__init__.py` — `create_app()` factory
  - `extensions.py` — db and migrate instances
  - `models/` — one file per model
  - `routes/` — blueprints (one per concern)
  - `services/` — business logic (static methods)
  - `providers/` — external data sources behind one interface (`get_provider(league)`)
  - `mcp/` — ScoutPro as a connector for Claude and ChatGPT (`/mcp`): protocol, tools, answer checking. Sign-in and setup: `docs/mcp.md`
  - `utils/` — shared helpers
- `templates/` — Jinja2 templates; shared UI macros in `templates/components/`
- `static/` — `css/app.css`, `js/` (`app.js` on every page), `icons.svg`, fonts
- `web/assets.py` — `static_url()` (fingerprinted, cached forever) and `icon()`
- `tools/build_icons.py` — rebuilds `static/icons.svg` when an icon is added
- `web/leagues.py` — supported leagues (FRC, FTC) and per-league facts (alliance size)
- `plans/` — work plans. Start with `plans/README.md`: it names the current work and where each piece stands
- `web/games/` — one definition module per game (form fields, metrics, column lists); every game has one
- `seed_data.py` — seeds home teams (FPRO, FPROTO) and games

## Development
```bash
source .venv/bin/activate
pip install -r requirements.txt
flask db upgrade
python seed_data.py
flask run --debug
```

## Database Migrations
```bash
flask db migrate -m "description"
flask db upgrade
```

## Testing
```bash
pytest
```

## Conventions
- Follow GPro patterns (PycharmProjects/generate-g-code)
- Short modules, separated concerns, DRY
- Service layer for business logic, thin routes
- JSON columns for flexible scouting data (game-specific)
- Nothing game-specific outside `web/games/<game>.py`: forms, stats and analytics are generic.
  New game = new definition module registered in `web/games/__init__.py`; new metric = one line in its `METRICS`
- UI: build pages from what `/styleguide` shows (`page_header`, `empty_state`, `icon('name')`, the classes in `app.css`).
  No inline scripts or styles, no assets from other sites, `static_url()` for every static file (`tests/test_frame.py` enforces it)
- A team's name is shown with `team_label(team)`, and `team_marks(team)` goes beside a bare team number: both add the
  Purple Alliance heart (`Team.purple_alliance`, tagged with the robot form's button, which saves as it is tapped)
  and the lucky bot clover (`LuckService`: a team ranked well above anything our scouts have seen from its robot,
  judged on the game's `STRENGTHS`)
- Who to scout next is decided in one place, `PriorityService.scouting_plan`, for the pages and Claude's
  `get_scouting_priorities` alike: a team is thin until it has `TARGET_REPORTS` scouted matches; thin teams we still
  have to play come first, then any other thin team. `templates/_priority.html` only draws the tiers it is given
- Scouting forms save through the outbox (`static/js/outbox.js`): `<form data-outbox="label" data-next="url">`, and the save route
  returns `_saved(next_url)`. Reports are kept on the phone and re-sent until they arrive, so saves must stay upserts
- Scouting works with no signal: `/scout/matches` carries every match's teams (`static/js/match-picker.js`), and
  `/scout/match-form` and `/scout/robot-form` are each one page for every robot, completed from the address.
  None may need a page per match or team
- Both scouting forms save only the fields that were touched (`data-changes-only`, `merge_form`): a robot's report is
  shared between scouts, and a scout's earlier match report reaches the form after it opens, or never with no signal
- `templates/sw.js` (served at `/sw.js`) keeps static files and visited pages on the phone; list any new shared
  script in `OFFLINE_FILES` in `web/assets.py`
- Built for slow venue connections: keep pages small, and anything said while waiting goes in `templates/components/waiting.html`
- Every page stays within 10 SQL queries however big the event (`tests/test_games.py` enforces it)
- Login: pick a home team (`Team.is_home`), then a name. Users aren't tied to a team.
- Everything is scoped to the current home team's league (`web/utils/current_team.py`):
  team numbers are only unique per league, so look teams up with `TeamService.get_by_number(s)`,
  and use `get_event_or_404` / `get_match_or_404` for records taken from the URL
- Never hard-code a team number; use `current_team()`
- Claude (or ChatGPT) reaches ScoutPro through `/mcp` as a user with an `email` (Google sign-in), not through the pages.
  Its tools (`web/mcp/tools.py`) call the services, take an event id rather than a session, and save answers
  only through `read_answers`
- `/connect` (`templates/connect.html`) is the page of instructions sent to students and parents for adding ScoutPro
  to their AI. It needs no sign-in, and has to follow the steps in Claude's and ChatGPT's own apps (`docs/mcp.md`)
- Outside `web/providers/`, nothing knows which API is in use: services call `get_provider(league)`
  and work with the canonical shapes in `web/providers/base.py` (`ExtEvent`, `ExtMatch`, ...)
- How teams have done this season (rank, record, averages, OPR at each event) comes from `StrengthService`,
  for pages and Claude's tools alike; a source's game-specific averages arrive labelled in `ExtStanding.extras`
- Pages never wait on a provider: the cache answers from its last copy and refreshes in the background, and anything
  provider-only on a page (rank, videos) is loaded after it renders. Adapters call `note_failure()` when a request fails
- Tests never hit the network: use the `fake_provider` fixture, or `tests/tba_fixtures.py` to replay
  the recorded TBA payloads in `tests/fixtures/tba/` (`tests/ftcscout_fixtures.py` and `tests/ftcevents_fixtures.py` do the same for FTCScout and FIRST)
