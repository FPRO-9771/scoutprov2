"""FRC and FTC home teams sharing one app: login, scoping, alliance size."""
import pytest

from web.extensions import db
from web.models import Event, Game, Match, Team, User
from web.services.team_service import TeamService


@pytest.fixture
def two_leagues(app):
    """FPRO (FRC 9771) and FPROTO (FTC 39391), each with an event, a match, and a
    team numbered 1234 so FRC and FTC numbers collide."""
    with app.app_context():
        fpro = Team(league='frc', number=9771, name='FPRO', is_home=True)
        fproto = Team(league='ftc', number=39391, name='FPROTO', is_home=True)
        frc_1234 = Team(league='frc', number=1234, name='FRC Bot')
        ftc_1234 = Team(league='ftc', number=1234, name='FTC Bot')
        frc_game = Game(name='Rebuilt', league='frc', score_config=[])
        ftc_game = Game(name='BioBuzz', league='ftc', score_config=[])
        db.session.add_all([fpro, fproto, frc_1234, ftc_1234, frc_game, ftc_game])
        db.session.commit()

        frc_event = Event(game_id=frc_game.id, name='FRC Traverse City')
        ftc_event = Event(game_id=ftc_game.id, name='FTC Qualifier')
        db.session.add_all([frc_event, ftc_event])
        frc_event.teams.extend([fpro, frc_1234])
        ftc_event.teams.extend([fproto, ftc_1234])
        db.session.commit()

        frc_match = Match(event_id=frc_event.id, number=1,
                          red_teams=[9771, 1234, 5555], blue_teams=[6666, 7777, 8888])
        ftc_match = Match(event_id=ftc_event.id, number=1,
                          red_teams=[39391, 1234], blue_teams=[2222, 3333])
        user = User(username='scout')
        db.session.add_all([frc_match, ftc_match, user])
        db.session.commit()

        yield {
            'fpro': fpro.id, 'fproto': fproto.id,
            'frc_event': frc_event.id, 'ftc_event': ftc_event.id,
            'frc_match': frc_match.id, 'ftc_match': ftc_match.id,
            'user': user.id,
        }


def _client(app, ids, team, event):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['user_id'] = ids['user']
        sess['username'] = 'scout'
        sess['team_id'] = ids[team]
        sess['event_id'] = ids[event]
    return client


@pytest.fixture
def ftc_client(app, two_leagues):
    return _client(app, two_leagues, 'fproto', 'ftc_event')


@pytest.fixture
def frc_client(app, two_leagues):
    return _client(app, two_leagues, 'fpro', 'frc_event')


# --- Login ---

def test_login_shows_team_picker(client, two_leagues):
    resp = client.get('/login')
    assert b'Select Your Team' in resp.data
    assert b'FPRO' in resp.data and b'FPROTO' in resp.data
    assert b'Select Your Name' not in resp.data


def test_pick_team_then_create_user(client, two_leagues):
    resp = client.get(f"/login?team={two_leagues['fproto']}")
    assert b'Select Your Name' in resp.data
    assert b'FPROTO' in resp.data

    resp = client.post('/login', data={'username': 'newkid'})
    assert resp.status_code == 302
    assert '/events' in resp.headers['Location']
    with client.session_transaction() as sess:
        assert sess['team_id'] == two_leagues['fproto']


def test_non_home_team_cannot_be_picked(client, app, two_leagues):
    with app.app_context():
        other = Team.query.filter_by(league='ftc', number=1234).first().id
    resp = client.get(f'/login?team={other}')
    assert b'Select Your Team' in resp.data


def test_single_home_team_skips_picker(client, app):
    with app.app_context():
        db.session.add(Team(league='frc', number=9771, name='FPRO', is_home=True))
        db.session.commit()
    resp = client.get('/login')
    assert b'Select Your Team' not in resp.data
    assert b'New Scout' in resp.data


def test_remembered_team_cookie(client, two_leagues):
    client.set_cookie('scout_team_id', str(two_leagues['fproto']))
    resp = client.get('/login')
    assert b'Select Your Name' in resp.data
    assert b'FPROTO' in resp.data


def test_switch_team_keeps_user(frc_client, two_leagues):
    resp = frc_client.get('/switch-team')
    assert '/login' in resp.headers['Location']
    with frc_client.session_transaction() as sess:
        assert 'team_id' not in sess
        assert 'event_id' not in sess
        assert sess['user_id'] == two_leagues['user']

    # Picking the other team goes straight to events — no need to pick a name again
    resp = frc_client.get(f"/login?team={two_leagues['fproto']}")
    assert '/events' in resp.headers['Location']


# --- Scoping ---

def test_events_page_shows_only_league_events(ftc_client):
    resp = ftc_client.get('/events')
    assert b'FTC Qualifier' in resp.data
    assert b'FRC Traverse City' not in resp.data


def test_cannot_select_other_league_event(ftc_client, two_leagues):
    ftc_client.get(f"/events?event_id={two_leagues['frc_event']}")
    with ftc_client.session_transaction() as sess:
        assert sess['event_id'] == two_leagues['ftc_event']


def test_stale_event_from_other_league_redirects(app, two_leagues):
    client = _client(app, two_leagues, 'fproto', 'frc_event')
    resp = client.get('/home')
    assert resp.status_code == 302
    assert '/events' in resp.headers['Location']


def test_team_detail_uses_league(ftc_client):
    resp = ftc_client.get('/teams/1234')
    assert b'FTC Bot' in resp.data
    assert b'FRC Bot' not in resp.data


def test_other_league_match_is_404(ftc_client, two_leagues):
    frc_match = two_leagues['frc_match']
    assert ftc_client.get(f'/scout/match/{frc_match}').status_code == 404
    assert ftc_client.get(f'/matches/prep/{frc_match}').status_code == 404
    assert ftc_client.get(f'/scout/match/{frc_match}/team/1234').status_code == 404


def test_match_teams_resolve_in_league(ftc_client, two_leagues):
    resp = ftc_client.get(f"/scout/match/{two_leagues['ftc_match']}")
    assert resp.status_code == 200
    assert b'FTC Bot' in resp.data
    assert b'FRC Bot' not in resp.data


def test_match_prep_uses_current_team(ftc_client, two_leagues):
    resp = ftc_client.get('/matches/prep')
    assert b'Team 39391' in resp.data
    assert f"/matches/prep/{two_leagues['ftc_match']}".encode() in resp.data


def test_team_service_get_by_numbers(app, two_leagues):
    with app.app_context():
        teams = TeamService.get_by_numbers('ftc', [1234, 39391, 9771])
        assert [(t.league, t.number) for t in teams] == [('ftc', 1234), ('ftc', 39391)]


# --- Admin ---

def test_admin_match_form_alliance_size(ftc_client, frc_client):
    ftc = ftc_client.get('/admin/matches').data
    assert b'name="red2"' in ftc and b'name="red3"' not in ftc
    frc = frc_client.get('/admin/matches').data
    assert b'name="red3"' in frc


def test_admin_create_ftc_match(ftc_client, app, two_leagues):
    ftc_client.post('/admin/matches/create', data={
        'number': 2, 'red1': 39391, 'red2': 1234, 'red3': 999, 'blue1': 2222, 'blue2': 3333,
    })
    with app.app_context():
        match = Match.query.filter_by(event_id=two_leagues['ftc_event'], number=2).first()
        assert match.red_teams == [39391, 1234]
        assert match.blue_teams == [2222, 3333]


def test_admin_cannot_edit_other_league_match(ftc_client, two_leagues):
    resp = ftc_client.post(f"/admin/matches/{two_leagues['frc_match']}/edit", data={'red1': 1})
    assert resp.status_code == 404


def test_admin_lists_only_league_games_and_events(ftc_client):
    games = ftc_client.get('/admin/games').data
    assert b'BioBuzz' in games and b'Rebuilt' not in games
    events = ftc_client.get('/admin/events').data
    assert b'FTC Qualifier' in events and b'FRC Traverse City' not in events


def test_admin_add_team_uses_league(ftc_client, app, two_leagues):
    ftc_client.post('/admin/teams/add', data={'number': 9771, 'name': 'FTC Twin'})
    with app.app_context():
        twin = Team.query.filter_by(league='ftc', number=9771).first()
        assert twin.name == 'FTC Twin'
        assert twin in db.session.get(Event, two_leagues['ftc_event']).teams


def test_ftc_tba_sync_blocked(ftc_client):
    resp = ftc_client.post('/admin/tba/sync-teams', follow_redirects=True)
    assert b'not available for FTC yet' in resp.data
