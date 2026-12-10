import pytest

from web import create_app, providers
from web.extensions import db as _db
from web.models import Game, Team, Event, Match, User
from web.services.cache_service import CacheService
from tests.fake_provider import FakeProvider


class TestConfig:
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    SECRET_KEY = 'test'
    TBA_API_KEY = 'test-key'


@pytest.fixture
def app():
    app = create_app(TestConfig)
    CacheService.clear()
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture(autouse=True)
def ftcscout_answering():
    """The adapter's pause-after-a-stall is shared state; start every test without it."""
    from web.providers.ftcscout import FTCScoutAdapter
    FTCScoutAdapter._paused_until = 0.0
    yield
    FTCScoutAdapter._paused_until = 0.0


@pytest.fixture
def fake_provider(app, monkeypatch):
    """FRC's data provider replaced by an in-memory fake — no HTTP. Fill its
    dicts (`event_matches`, `rankings`, ...) to set what the app sees."""
    provider = FakeProvider()
    monkeypatch.setitem(providers.ADAPTERS, provider.league, lambda: provider)
    CacheService.clear()
    yield provider
    CacheService.clear()


@pytest.fixture
def no_ftc_provider(app, monkeypatch):
    """FTC with no data source registered, as a league is before it has an adapter."""
    monkeypatch.delitem(providers.ADAPTERS, 'ftc')
    CacheService.clear()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seeded_app(app):
    """App with team 9771, a game, event, teams, matches, and a user."""
    with app.app_context():
        team = Team(league='frc', number=9771, name='FPRO', is_home=True)
        team2 = Team(league='frc', number=1234, name='TestBot')
        team3 = Team(league='frc', number=5678, name='RoboTeam')
        game = Game(name='Rebuilt', league='frc', score_config=[])
        _db.session.add_all([team, team2, team3, game])
        _db.session.commit()

        event = Event(game_id=game.id, name='Traverse City', external_key='2025mitraverse')
        event.teams.extend([team, team2, team3])
        _db.session.add(event)
        _db.session.commit()

        match = Match(event_id=event.id, number=1,
                      red_teams=[9771, 1234, 5678], blue_teams=[4321, 8765, 2468])
        _db.session.add(match)
        _db.session.commit()

        user = User(username='testscout')
        _db.session.add(user)
        _db.session.commit()

    yield app


@pytest.fixture
def authed_client(seeded_app):
    """Client logged in with a user and event selected."""
    client = seeded_app.test_client()
    with client.session_transaction() as sess:
        with seeded_app.app_context():
            user = User.query.filter_by(username='testscout').first()
            event = Event.query.first()
            sess['user_id'] = user.id
            sess['username'] = user.username
            sess['team_id'] = Team.query.filter_by(number=9771).first().id
            sess['event_id'] = event.id
            sess['event_name'] = event.name
    return client
