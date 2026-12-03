from datetime import date

import pytest

from web.extensions import db
from web.models import Event, Game, Match, Team
from web.providers.base import FINAL, PLAYOFF, QUAL, ExtEvent, ExtMatch, ExtTeam
from web.services.import_service import ImportService

KEY = 'fake-event'


@pytest.fixture
def game(app, fake_provider):
    game = Game(name='Rebuilt', league='frc', score_config=[])
    db.session.add(game)
    db.session.commit()
    return game


@pytest.fixture
def event(game):
    event = Event(game_id=game.id, name='Traverse City', external_key=KEY)
    db.session.add(event)
    db.session.commit()
    return event


def test_import_event(game, fake_provider):
    fake_provider.events[KEY] = ExtEvent(
        key=KEY, name='Traverse City District', city='Traverse City',
        state_prov='MI', start_date=date(2026, 3, 19),
    )
    event = ImportService.import_event(KEY, game.id)
    assert event.name == 'Traverse City District'
    assert event.external_key == KEY
    assert event.location == 'Traverse City, MI'
    assert event.date == date(2026, 3, 19)

    # Importing again updates the same row
    fake_provider.events[KEY].name = 'Renamed'
    assert ImportService.import_event(KEY, game.id).id == event.id
    assert Event.query.count() == 1
    assert event.name == 'Renamed'


def test_import_event_unknown_key(game):
    assert ImportService.import_event('nope', game.id) is None
    assert Event.query.count() == 0


def test_import_event_without_location(game, fake_provider):
    fake_provider.events[KEY] = ExtEvent(key=KEY, name='Somewhere')
    assert ImportService.import_event(KEY, game.id).location is None


def test_import_team_events_skips_existing(game, event, fake_provider):
    fake_provider.team_events[(9771, 2026)] = [
        ExtEvent(key=KEY, name='Already Here'),
        ExtEvent(key='fake-2', name='New One', city='Big Rapids'),
    ]
    created, skipped = ImportService.import_team_events(9771, 2026, game.id)
    assert (created, skipped) == (['New One'], ['Already Here'])
    assert event.name == 'Traverse City'   # not overwritten
    assert Event.query.filter_by(external_key='fake-2').one().location == 'Big Rapids'


def test_import_event_teams(event, fake_provider):
    db.session.add(Team(league='frc', number=9771, name='FPRO'))
    db.session.commit()
    fake_provider.event_teams[KEY] = [ExtTeam(9771, 'Ignored'), ExtTeam(1234, 'TestBot')]

    assert ImportService.import_event_teams(event.id) == 2
    assert sorted(t.number for t in event.teams) == [1234, 9771]
    new = Team.query.filter_by(number=1234).one()
    assert (new.league, new.name) == ('frc', 'TestBot')
    assert Team.query.filter_by(number=9771).one().name == 'FPRO'   # existing team kept
    assert ImportService.import_event_teams(event.id) == 0          # already linked


def test_import_event_matches_quals_only(event, fake_provider):
    fake_provider.event_matches[KEY] = [
        ExtMatch(key='q1', level=QUAL, level_raw='qm', number=1, red=[9771, 1, 2], blue=[3, 4, 5]),
        ExtMatch(key='sf1', level=PLAYOFF, level_raw='sf', number=1, red=[9771], blue=[1]),
        ExtMatch(key='f1', level=FINAL, level_raw='f', number=1, red=[9771], blue=[1]),
    ]
    assert ImportService.import_event_matches(event.id) == 1
    match = Match.query.one()
    assert (match.number, match.external_key) == (1, 'q1')
    assert (match.red_teams, match.blue_teams) == ([9771, 1, 2], [3, 4, 5])

    # A re-sync updates the schedule in place
    fake_provider.event_matches[KEY][0].red = [9771, 7, 8]
    assert ImportService.import_event_matches(event.id) == 1
    assert Match.query.one().red_teams == [9771, 7, 8]


def test_imports_need_an_external_key(event, fake_provider):
    event.external_key = None
    db.session.commit()
    assert ImportService.import_event_teams(event.id) == 0
    assert ImportService.import_event_matches(event.id) == 0
    assert fake_provider.calls == []
