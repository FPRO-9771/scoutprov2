"""Parity: what the app derives from TBA data must not change.

The snapshots in tests/fixtures/parity/ were produced by the code as it was
before external data moved behind `web/providers/`, from the recorded payloads
in tests/fixtures/tba/. Any refactor of that path must reproduce them exactly.

`UPDATE_PARITY=1 pytest tests/test_tba_parity.py` rewrites the snapshots —
only do that for an intended behaviour change, or after re-recording fixtures.
"""
import json
import os
from pathlib import Path

import pytest

from web.extensions import db
from web.models import Event, Game, Match, Team
from web.services.cache_service import CacheService
from web.services.import_service import ImportService
from web.services.priority_service import PriorityService
from web.services.team_summary_service import TeamSummaryService
from tests.tba_fixtures import (
    EVENT_KEY, OTHER_TEAM, OUR_TEAM, YEAR, mid_event_matches, tba_fixtures,
)

SNAPSHOTS = Path(__file__).parent / 'fixtures' / 'parity'


# --- Adapters to the code under test (the only part a refactor may touch) ---

def _import_team_events(game):
    return ImportService.import_team_events(f'frc{OUR_TEAM}', YEAR, game.id)


def _remote_summary(team_number, event_key):
    return TeamSummaryService.build_tba(team_number, f'frc{team_number}', event_key)


def _event_key(event):
    return event.tba_event_key


def _match_key(match):
    return match.tba_match_key


# --- Snapshot plumbing ---

def assert_matches_snapshot(name, actual):
    path = SNAPSHOTS / f'{name}.json'
    actual = json.loads(json.dumps(actual))   # normalise tuples / int keys
    if os.environ.get('UPDATE_PARITY'):
        SNAPSHOTS.mkdir(exist_ok=True)
        path.write_text(json.dumps(actual, indent=1, sort_keys=True) + '\n')
    assert actual == json.loads(path.read_text())


@pytest.fixture
def game(app):
    CacheService.clear()
    game = Game(name='Rebuilt', league='frc', score_config=[])
    db.session.add(game)
    db.session.commit()
    yield game
    CacheService.clear()


def _event_row(event):
    return {
        'key': _event_key(event),
        'name': event.name,
        'location': event.location,
        'date': event.date.isoformat() if event.date else None,
    }


def _next(result):
    if result is None:
        return None
    out = {k: v for k, v in result.items() if k != 'match'}
    out['match_number'] = result['match'].number
    return out


# --- Imports ---

def test_import_parity(game):
    with tba_fixtures():
        event = ImportService.import_event(EVENT_KEY, game.id)
        created, skipped = _import_team_events(game)
        created_again, skipped_again = _import_team_events(game)
        team_count = ImportService.import_event_teams(event.id)
        match_count = ImportService.import_event_matches(event.id)

    assert_matches_snapshot('import', {
        'event': _event_row(event),
        'team_events': {
            'created': created, 'skipped': skipped,
            'created_again': created_again, 'skipped_again': skipped_again,
            'rows': [_event_row(e) for e in Event.query.order_by(Event.id)],
        },
        'teams': {
            'count': team_count,
            'linked': sorted(t.number for t in event.teams),
            'rows': [[t.league, t.number, t.name] for t in Team.query.order_by(Team.number)],
        },
        'matches': {
            'count': match_count,
            'rows': [
                [m.number, m.red_teams, m.blue_teams, _match_key(m)]
                for m in Match.query.order_by(Match.number)
            ],
        },
    })


# --- Team summary (rank, past events, videos) ---

@pytest.mark.parametrize('team_number,event_key', [
    (OUR_TEAM, EVENT_KEY),
    (OUR_TEAM, '2026mibig'),
    (OTHER_TEAM, EVENT_KEY),
    (OUR_TEAM, None),
])
def test_team_summary_parity(game, team_number, event_key):
    with tba_fixtures():
        summary = _remote_summary(team_number, event_key)
    assert_matches_snapshot(f'summary_{team_number}_{event_key}', summary)


def test_team_summary_parity_when_tba_is_down(game):
    with tba_fixtures(overrides={
        f'/event/{EVENT_KEY}/rankings': None,
        f'/team/frc{OUR_TEAM}/events/{YEAR}': None,
    }):
        summary = _remote_summary(OUR_TEAM, EVENT_KEY)
    assert summary == {'rank': None, 'past_events': [], 'videos': []}


# --- Priority (completed matches, next match, who to watch) ---

def _priority_snapshot(event):
    return {
        'completed': sorted(PriorityService.get_completed_match_keys(event)),
        'priority_teams': PriorityService.get_priority_teams(event, OUR_TEAM),
        'next_match': _next(PriorityService.get_next_match(event, OUR_TEAM)),
        'next_scouting_match': _next(PriorityService.get_next_scouting_match(event, OUR_TEAM)),
    }


@pytest.fixture
def imported_event(game):
    with tba_fixtures():
        event = ImportService.import_event(EVENT_KEY, game.id)
        ImportService.import_event_matches(event.id)
    CacheService.clear()
    return event


def test_priority_parity_event_finished(imported_event):
    with tba_fixtures():
        snapshot = _priority_snapshot(imported_event)
    assert_matches_snapshot('priority_finished', snapshot)


def test_priority_parity_mid_event(imported_event):
    with tba_fixtures(overrides={f'/event/{EVENT_KEY}/matches': mid_event_matches()}):
        snapshot = _priority_snapshot(imported_event)
    assert_matches_snapshot('priority_mid_event', snapshot)
