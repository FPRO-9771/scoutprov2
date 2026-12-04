import pytest

from web.extensions import db
from web.models import Team, User, Event, Game, Match, Outcome, Robot


def test_index_redirects_to_home(client):
    resp = client.get('/')
    assert resp.status_code == 302
    assert '/home' in resp.headers['Location']


def test_home_redirects_to_login(client):
    resp = client.get('/home')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_login_page_renders(client):
    resp = client.get('/login')
    assert resp.status_code == 200
    assert b'ScoutPro' in resp.data


def test_create_user(client, app):
    with app.app_context():
        Team(league='frc', number=9771, name='FPRO', is_home=True)
        db.session.add(Team(league='frc', number=9771, name='FPRO', is_home=True))
        db.session.commit()

    resp = client.post('/login', data={'username': 'testscout'}, follow_redirects=False)
    assert resp.status_code == 302
    assert '/events' in resp.headers['Location']


def test_create_duplicate_user(client, app):
    with app.app_context():
        team = Team(league='frc', number=9771, name='FPRO', is_home=True)
        db.session.add(team)
        db.session.commit()
        db.session.add(User(username='scout1'))
        db.session.commit()

    client.post('/login', data={'username': 'scout1'})
    resp = client.get('/login')
    assert resp.status_code == 200


def test_select_existing_user(client, app):
    with app.app_context():
        team = Team(league='frc', number=9771, name='FPRO', is_home=True)
        db.session.add(team)
        db.session.commit()
        user = User(username='scout1')
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    resp = client.get(f'/login?select_user={user_id}', follow_redirects=False)
    assert resp.status_code == 302
    assert '/events' in resp.headers['Location']


def test_logout_clears_session(client, app):
    with app.app_context():
        db.session.add(Team(league='frc', number=9771, name='FPRO', is_home=True))
        db.session.commit()

    client.post('/login', data={'username': 'testscout'})
    resp = client.get('/logout', follow_redirects=False)
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']

    resp = client.get('/home')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_event_selection(client, app):
    with app.app_context():
        db.session.add(Team(league='frc', number=9771, name='FPRO', is_home=True))
        db.session.commit()

    client.post('/login', data={'username': 'testscout'})

    with app.app_context():
        game = Game(name='Rebuilt', league='frc', score_config=[])
        db.session.add(game)
        db.session.commit()
        event = Event(game_id=game.id, name='Traverse City', location='TC, MI')
        db.session.add(event)
        db.session.commit()
        event_id = event.id

    resp = client.get(f'/events?event_id={event_id}', follow_redirects=False)
    assert resp.status_code == 302


def test_events_page_renders(client, app):
    with app.app_context():
        db.session.add(Team(league='frc', number=9771, name='FPRO', is_home=True))
        db.session.commit()

    client.post('/login', data={'username': 'testscout'})
    resp = client.get('/events')
    assert resp.status_code == 200
    assert b'Select Event' in resp.data


def test_home_renders_with_session(authed_client):
    resp = authed_client.get('/home')
    assert resp.status_code == 200
    assert b'Match Prep' in resp.data


def test_robot_list_renders(authed_client):
    resp = authed_client.get('/scout/robots')
    assert resp.status_code == 200
    assert b'Scout a Robot' in resp.data


def test_match_list_renders(authed_client):
    resp = authed_client.get('/scout/matches')
    assert resp.status_code == 200
    assert b'Scout a Match' in resp.data


def test_analytics_renders(authed_client):
    resp = authed_client.get('/analytics/')
    assert resp.status_code == 200
    assert b'Analytics' in resp.data


def test_admin_renders(authed_client):
    resp = authed_client.get('/admin/')
    assert resp.status_code == 200
    assert b'Admin Panel' in resp.data


def test_404_page(authed_client):
    resp = authed_client.get('/nonexistent-page')
    assert resp.status_code == 404
    assert b'Page not found' in resp.data


def test_team_search_redirects(authed_client):
    resp = authed_client.get('/teams/search?q=9771', follow_redirects=False)
    assert resp.status_code == 302
    assert '/teams/9771' in resp.headers['Location']


def test_team_search_not_found(authed_client):
    resp = authed_client.get('/teams/search?q=9999', follow_redirects=True)
    assert b'not found' in resp.data or b'not registered' in resp.data


# --- Scoring guide ---

def test_scoring_guide_renders_markdown(authed_client, seeded_app):
    with seeded_app.app_context():
        Game.query.first().scoring_guide = '## Auto\n\n| Action | Points |\n| --- | --: |\n| LEAVE | 3 |'
        db.session.commit()
    resp = authed_client.get('/scoring-guide')
    assert resp.status_code == 200
    assert b'<h2>Auto</h2>' in resp.data
    assert b'<table>' in resp.data
    assert b'How do the points work?' in authed_client.get('/home').data


def test_scoring_guide_escapes_html(authed_client, seeded_app):
    with seeded_app.app_context():
        Game.query.first().scoring_guide = '<script>alert(1)</script> [x](javascript:alert(1))'
        db.session.commit()
    resp = authed_client.get('/scoring-guide')
    assert b'<script>alert(1)' not in resp.data
    assert b'href="javascript:' not in resp.data


def test_scoring_guide_empty(authed_client):
    resp = authed_client.get('/scoring-guide')
    assert resp.status_code == 200
    assert b'No scoring guide' in resp.data
    assert b'How do the points work?' not in authed_client.get('/home').data


def test_admin_updates_scoring_guide(authed_client, seeded_app):
    with seeded_app.app_context():
        game_id = Game.query.first().id
    authed_client.post(f'/admin/games/{game_id}/update',
                       data={'name': 'Reefscape', 'score_config': '[]', 'scoring_guide': '## Auto'})
    with seeded_app.app_context():
        assert db.session.get(Game, game_id).scoring_guide == '## Auto'


# --- Game-definition scouting forms (BioBuzz) ---

@pytest.fixture
def biobuzz_client(authed_client, seeded_app):
    with seeded_app.app_context():
        Game.query.first().name = 'BioBuzz'
        db.session.commit()
    return authed_client


def test_biobuzz_robot_form_round_trip(biobuzz_client, seeded_app):
    resp = biobuzz_client.get('/scout/robot/1234')
    assert resp.status_code == 200
    assert b'Drivetrain' in resp.data

    resp = biobuzz_client.post('/scout/robot/1234', data={
        'drivetrain': 'swerve', 'drive_speed': '4', 'launch_type': 'flywheel',
        'pieces': ['pollen', 'nectar'], 'pickup_sources': ['floor', 'bogus'],
        'capacity': '3', 'flower_top': 'yes', 'garden_push': 'no', 'auto_tips': '2',
    })
    assert resp.status_code == 302
    with seeded_app.app_context():
        data = Robot.query.one().scouting_data
    assert data['drivetrain'] == 'swerve'
    assert data['drive_speed'] == 4
    assert data['pieces'] == ['pollen', 'nectar']
    assert data['pickup_sources'] == ['floor']
    assert data['flower_top'] is True
    assert data['garden_push'] is False
    assert data['hive_guard'] is None
    assert data['auto_tips'] == 2

    resp = biobuzz_client.get('/scout/robot/1234')
    assert b'id="f-drivetrain-swerve"\n       value="swerve" autocomplete="off" checked' in resp.data


def test_biobuzz_match_form_round_trip(biobuzz_client, seeded_app):
    with seeded_app.app_context():
        match_id = Match.query.first().id
    url = f'/scout/match/{match_id}/team/1234'
    resp = biobuzz_client.get(url)
    assert resp.status_code == 200
    assert b'CELL launches' in resp.data

    resp = biobuzz_client.post(url, data={
        'auton_start': 'near', 'auton_leave': 'yes', 'auton_preload_made': '9',
        'teleop_cell_made': '12', 'teleop_cell_missed': '3', 'teleop_defense': '2',
        'teleop_driving': '7', 'problems': ['tipped'],
    })
    assert resp.status_code == 302
    with seeded_app.app_context():
        data = Outcome.query.one().scouting_data
    assert data['auton_preload_made'] == 4  # clamped to the 4-piece limit
    assert data['teleop_cell_made'] == 12
    assert data['teleop_cell_missed'] == 3
    assert data['teleop_defense'] == 2
    assert data['teleop_driving'] is None  # out of range
    assert data['teleop_flower_placed'] == 0
    assert data['problems'] == ['tipped']
    assert biobuzz_client.get(url).status_code == 200


def test_legacy_forms_still_used_for_other_games(authed_client, seeded_app):
    resp = authed_client.get('/scout/robot/1234')
    assert b'Shooter System' in resp.data


def _scout_biobuzz_match(client, app, team_number, **data):
    with app.app_context():
        match_id = Match.query.first().id
    client.post(f'/scout/match/{match_id}/team/{team_number}', data=data)
    return match_id


def test_biobuzz_stats_pages(biobuzz_client, seeded_app):
    biobuzz_client.post('/scout/robot/1234', data={
        'drivetrain': 'swerve', 'launch_type': 'flywheel', 'launch_range': 'mid',
        'hive_guard': 'no', 'notes': 'Fast cycles',
    })
    match_id = _scout_biobuzz_match(
        biobuzz_client, seeded_app, 1234,
        auton_preload_made='3', auton_extra_made='1', auton_leave='yes',
        teleop_cell_made='12', teleop_cell_missed='4', teleop_defense='2',
        problems=['tipped'], notes='Great shooter')

    resp = biobuzz_client.get('/analytics/')
    assert resp.status_code == 200
    assert b'Acc%' in resp.data and b'>12.0<' in resp.data

    resp = biobuzz_client.get('/teams/1234')
    assert resp.status_code == 200
    for text in (b'Range: Mid', b'No HIVE guard', b'Fast cycles', b'Tipped over &times;1',
                 b'Great shooter', b'A-CELL', b'75%'):
        assert text in resp.data, text

    resp = biobuzz_client.get(f'/matches/prep/{match_id}')
    assert resp.status_code == 200
    assert b'matchup-table' in resp.data and b'Def%' in resp.data
    assert b'12.0' in resp.data


def test_biobuzz_no_show_excluded_from_averages(biobuzz_client, seeded_app):
    from web.games import biobuzz
    from web.services.game_stats_service import GameStatsService

    _scout_biobuzz_match(biobuzz_client, seeded_app, 1234, teleop_cell_made='10')
    with seeded_app.app_context():
        team = Team.query.filter_by(number=1234).one()
        scout2 = User(username='scout2')
        db.session.add(scout2)
        db.session.commit()
        db.session.add(Outcome(match_id=Match.query.first().id, team_id=team.id, user_id=scout2.id,
                               scouting_data={'teleop_cell_made': 0, 'problems': ['no_show']}))
        db.session.commit()

    with seeded_app.test_request_context():
        event = Event.query.first()
        team = Team.query.filter_by(number=1234).one()
        stats = GameStatsService.event_stats(event, biobuzz)['teams'][team.id]
    assert stats['count'] == 2
    assert stats['values']['teleop_cells'] == 10.0
    assert stats['flags'] == [{'label': 'No show', 'count': 1}]
