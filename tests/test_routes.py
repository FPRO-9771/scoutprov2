from urllib.parse import parse_qs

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


def _header(client, url):
    page = client.get(url).get_data(as_text=True)
    return page[page.index('nav-actions'):page.index('nav-user')]


def test_header_shows_an_empty_star_and_0_before_the_scout_earns_any(authed_client):
    header = _header(authed_client, '/scout/robots')
    assert 'scout-stars-none' in header and '#star"' in header and '</svg>0</a>' in header
    assert b'earn gold stars' in authed_client.get('/home').data


def test_header_shows_the_scouts_gold_stars(authed_client, seeded_app):
    """Saving a report shows at once, on every page: the leaderboard kept in memory is dropped."""
    assert 'scout-stars-none' in _header(authed_client, '/home')

    with seeded_app.app_context():
        from web.models import Match, Team, User
        from web.services.outcome_service import OutcomeService
        OutcomeService.save_outcome(Match.query.first().id, Team.query.first().id, User.query.first().id, {})

    for url in ('/home', '/scout/robots'):
        header = _header(authed_client, url)
        assert 'scout-stars-none' not in header and '#star-fill"' in header and '</svg>5</a>' in header, url
    assert 'aria-label="5 gold stars"' in authed_client.get('/home').get_data(as_text=True)


def test_header_has_no_star_before_an_event_is_picked(client, app):
    with client.session_transaction() as sess:
        sess['user_id'], sess['username'] = 1, 'someone'
    assert b'scout-stars' not in client.get('/connect').data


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


def test_analytics_team_numbers_link_to_team_pages(authed_client):
    page = authed_client.get('/analytics/').data.decode()
    assert '<a href="/teams/1234" class="fw-bold">1234</a>' in page


def test_analytics_ranks_load_after_the_page(authed_client, fake_provider):
    fake_provider.rankings['2025mitraverse'] = {9771: 2, 1234: 1}
    page = authed_client.get('/analytics/').data.decode()
    assert 'data-ranks-url="/analytics/ranks"' in page and 'js/event-ranks.js' in page
    assert 'data-rank="1234"' in page
    assert authed_client.get('/analytics/ranks').get_json() == {'9771': 2, '1234': 1}


def test_analytics_opens_sorted_by_the_games_teleop_column(authed_client):
    page = authed_client.get('/analytics/').data.decode()
    assert 'data-col="3" data-sort=desc>T-Fuel' in page
    assert 'data-remember-sort="analytics-' in page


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
    resp = biobuzz_client.get('/scout/robot-form')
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

    report = parse_qs(biobuzz_client.get('/scout/robot/1234/report').get_json()['body'])
    assert report['drivetrain'] == ['swerve'] and report['pieces'] == ['pollen', 'nectar']
    assert report['flower_top'] == ['yes'] and report['garden_push'] == ['no'] and 'hive_guard' not in report


def test_robot_save_changes_only_the_fields_the_scout_touched(biobuzz_client, seeded_app):
    """Several scouts add to one robot's report. A form that opened blank (no
    signal) or from an old copy must not wipe what the others entered."""
    def robot():
        with seeded_app.app_context():
            return Robot.query.one().scouting_data

    biobuzz_client.post('/scout/robot/1234', data={
        '_changes_only': '1', '_changed': ['drivetrain', 'pieces', 'flower_top'],
        'drivetrain': 'swerve', 'pieces': ['pollen', 'nectar'], 'flower_top': 'yes'})
    assert robot()['drivetrain'] == 'swerve' and robot()['hive_guard'] is None

    # A second scout, whose form shows none of that, adds one answer and clears another
    biobuzz_client.post('/scout/robot/1234', data={
        '_changes_only': '1', '_changed': ['hive_guard', 'pieces'], 'hive_guard': 'no', 'capacity': '3'})
    assert robot()['drivetrain'] == 'swerve' and robot()['flower_top'] is True
    assert robot()['hive_guard'] is False and robot()['pieces'] == []
    assert robot()['capacity'] != 3             # in the form, but not touched

    # Saving a form nobody touched changes nothing
    before = robot()
    biobuzz_client.post('/scout/robot/1234', data={'_changes_only': '1'})
    assert robot() == before


def test_purple_alliance_tag_is_kept_on_the_team(biobuzz_client, seeded_app):
    """The robot form's Purple Alliance button tags the team, not this season's
    robot: tagging alone doesn't count as scouting the robot."""
    def team():
        with seeded_app.app_context():
            return Team.query.filter_by(number=1234).one()

    biobuzz_client.post('/scout/robot/1234', data={
        '_changes_only': '1', '_changed': 'purple_alliance', 'purple_alliance': 'yes'})
    assert team().purple_alliance
    with seeded_app.app_context():
        assert Robot.query.count() == 0
    assert parse_qs(biobuzz_client.get('/scout/robot/1234/report').get_json()['body']) == {'purple_alliance': ['yes']}

    # The button itself saves as it is tapped, without the rest of the form
    biobuzz_client.post('/scout/robot/1234/purple-alliance', data={'purple_alliance': ''})
    assert not team().purple_alliance
    resp = biobuzz_client.post('/scout/robot/1234/purple-alliance', data={'purple_alliance': 'yes'},
                               headers={'X-Outbox': '1'})
    assert resp.get_json() == {'ok': True} and team().purple_alliance
    with seeded_app.app_context():
        assert Robot.query.count() == 0

    # The heart shows beside the team, and the match picker knows who is purple
    assert 'purple-mark' in biobuzz_client.get('/scout/robots').get_data(as_text=True)
    assert "data-purple='[1234]'" in biobuzz_client.get('/scout/matches').get_data(as_text=True)
    assert 'purple-alliance-badge' in biobuzz_client.get('/teams/1234').get_data(as_text=True)

    # A form that didn't touch the button leaves the tag alone
    biobuzz_client.post('/scout/robot/1234', data={
        '_changes_only': '1', '_changed': 'drivetrain', 'drivetrain': 'swerve'})
    assert team().purple_alliance

    # Untagging, along with another answer
    biobuzz_client.post('/scout/robot/1234', data={
        '_changes_only': '1', '_changed': ['purple_alliance', 'drivetrain'], 'drivetrain': 'tank'})
    assert not team().purple_alliance
    assert 'purple-mark' not in biobuzz_client.get('/scout/robots').get_data(as_text=True)


def test_biobuzz_match_form_round_trip(biobuzz_client, seeded_app):
    with seeded_app.app_context():
        match_id = Match.query.first().id
    url = f'/scout/match/{match_id}/team/1234'
    resp = biobuzz_client.get('/scout/match-form')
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
    # ...and the form gets it back as it would submit it
    report = parse_qs(biobuzz_client.get(f'{url}/report').get_json()['body'])
    assert report['auton_leave'] == ['yes'] and report['teleop_cell_made'] == ['12']
    assert report['problems'] == ['tipped'] and 'teleop_driving' not in report


def test_match_save_changes_only_the_fields_the_scout_touched(biobuzz_client, seeded_app):
    """A scout's earlier report reaches the form after it opens, or never with
    no signal. Saving a form that opened blank must not wipe that report."""
    with seeded_app.app_context():
        match_id = Match.query.first().id
    url = f'/scout/match/{match_id}/team/1234'

    def report():
        with seeded_app.app_context():
            return Outcome.query.one().scouting_data

    # The first report: untouched fields are saved as the form shows them
    biobuzz_client.post(url, data={
        '_changes_only': '1', '_changed': ['auton_leave', 'teleop_cell_made'],
        'auton_leave': 'yes', 'teleop_cell_made': '12', 'teleop_cell_missed': '0'})
    assert report()['auton_leave'] is True and report()['teleop_cell_made'] == 12
    assert report()['teleop_cell_missed'] == 0 and report()['teleop_defense'] is None

    # Reopened blank, one answer added
    biobuzz_client.post(url, data={
        '_changes_only': '1', '_changed': 'teleop_defense', 'teleop_defense': '2', 'teleop_cell_made': '0'})
    assert report()['teleop_defense'] == 2
    assert report()['auton_leave'] is True and report()['teleop_cell_made'] == 12

    # A phone still holding the form from before sends the whole report, as it always did
    biobuzz_client.post(url, data={'teleop_cell_made': '5'})
    assert report()['teleop_cell_made'] == 5 and report()['auton_leave'] is None


def _scout_biobuzz_match(client, app, team_number, **data):
    with app.app_context():
        match_id = Match.query.first().id
    client.post(f'/scout/match/{match_id}/team/{team_number}', data=data)
    return match_id


def test_biobuzz_stats_pages(biobuzz_client, seeded_app, fake_provider):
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
    assert b'matchup-table' in resp.data and b'Defense' in resp.data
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
        match2 = Match(event_id=Event.query.first().id, number=2,
                       red_teams=[9771, 1234, 5678], blue_teams=[4321, 8765, 2468])
        db.session.add(match2)
        db.session.flush()
        db.session.add(Outcome(match_id=match2.id, team_id=team.id, user_id=scout2.id,
                               scouting_data={'teleop_cell_made': 0, 'problems': ['no_show']}))
        db.session.commit()

    with seeded_app.test_request_context():
        event = Event.query.first()
        team = Team.query.filter_by(number=1234).one()
        stats = GameStatsService.event_stats(event, biobuzz)['teams'][team.id]
    assert stats['count'] == 2
    assert stats['values']['teleop_cells'] == 10.0
    assert stats['flags'] == [{'label': 'No show', 'count': 1}]


# --- Several scouts watching the same robot in the same match ---

def _add_report(app, team_number, username, match_number=1, **data):
    with app.app_context():
        user = User.query.filter_by(username=username).first() or User(username=username)
        db.session.add(user)
        db.session.flush()
        team = Team.query.filter_by(number=team_number).first()
        match = Match.query.filter_by(number=match_number).first()
        db.session.add(Outcome(match_id=match.id, team_id=team.id, user_id=user.id,
                               scouting_data=data))
        db.session.commit()


def _team_stats(app, team_number):
    from web.games import biobuzz
    from web.services.game_stats_service import GameStatsService
    from flask import g
    with app.test_request_context():
        g.pop('game_stats', None)       # the per-request cache outlives a request in tests
        team = Team.query.filter_by(number=team_number).first()
        return GameStatsService.event_stats(Event.query.first(), biobuzz)['teams'][team.id]


def test_combine_reports_of_one_match():
    from web.games import biobuzz
    from web.games.fields import combine, fields_in_tabs
    fields = fields_in_tabs(biobuzz.MATCH_TABS)

    one = {'teleop_cell_made': 9, 'notes': 'kept as is'}
    assert combine(fields, [one]) is one

    row = combine(fields, [
        {'teleop_cell_made': 10, 'teleop_park': True, 'auton_leave': True, 'auton_start': 'near',
         'teleop_driving': 4, 'teleop_defense': 0, 'problems': ['tipped'], 'notes': 'a'},
        {'teleop_cell_made': 12, 'teleop_park': False, 'auton_leave': True, 'auton_start': 'far',
         'teleop_driving': 5, 'teleop_defense': 0, 'problems': [], 'notes': 'b'},
        {'teleop_cell_made': 11, 'teleop_park': False, 'auton_leave': None, 'auton_start': 'far',
         'teleop_driving': None, 'teleop_defense': 2, 'problems': ['penalties']},
    ])
    assert row['teleop_cell_made'] == 11                  # counters: average
    assert row['teleop_park'] is False                    # yes/no: majority
    assert row['auton_leave'] is True                     # blanks don't vote
    assert row['auton_start'] == 'far'                    # choice: most common
    assert row['teleop_driving'] == 4.5                   # rating: average of those given
    assert row['teleop_defense'] == 0                     # one of three saw defense: not enough
    assert row['problems'] == ['tipped', 'penalties']     # any scout, in the form's order
    assert row['auton_park'] is None                      # nobody answered
    assert 'notes' not in row


def test_biobuzz_stats_count_matches_not_reports(biobuzz_client, seeded_app):
    """Three scouts on one match must not outweigh one scout on another, and a
    breakdown three scouts all saw is still one breakdown."""
    with seeded_app.app_context():
        event = Event.query.first()
        for number in (2, 3, 4):
            db.session.add(Match(event_id=event.id, number=number,
                                 red_teams=[9771, 1234, 5678], blue_teams=[4321, 8765, 2468]))
        db.session.commit()

    for scout in ('a', 'b', 'c'):
        _add_report(seeded_app, 1234, scout, match_number=1, teleop_cell_made=2,
                    teleop_cell_missed=2, problems=['died'])
    _add_report(seeded_app, 1234, 'a', match_number=2, teleop_cell_made=10, teleop_cell_missed=0)
    for match_number in (3, 4):
        _add_report(seeded_app, 1234, 'a', match_number=match_number, teleop_cell_made=6,
                    teleop_cell_missed=0)

    stats = _team_stats(seeded_app, 1234)
    assert (stats['count'], stats['reports']) == (4, 6)
    assert stats['values']['teleop_cells'] == 6.0         # (2 + 10 + 6 + 6) / 4, not 26 / 6
    assert stats['values']['teleop_accuracy'] == 92       # 24 made of 26 attempts
    assert stats['flags'] == [{'label': 'Stopped working', 'count': 1}]
    assert stats['unreliable']                            # 1 of 4 matches

    page = biobuzz_client.get('/teams/1234').data.decode()
    assert 'Stopped working &times;1' in page
    assert 'Based on 4 matches (6 scouting reports)' in page
    assert 'table-sticky-first' in page
    assert 'table-sticky-first' in biobuzz_client.get('/analytics/').data.decode()


def test_biobuzz_one_problem_in_five_matches_is_not_flagged(biobuzz_client, seeded_app):
    with seeded_app.app_context():
        event = Event.query.first()
        for number in (2, 3, 4, 5):
            db.session.add(Match(event_id=event.id, number=number,
                                 red_teams=[9771, 1234, 5678], blue_teams=[4321, 8765, 2468]))
        db.session.commit()
    for scout in ('a', 'b', 'c'):                         # 3 of 7 reports, but 1 of 5 matches
        _add_report(seeded_app, 1234, scout, match_number=1, problems=['tipped'])
    for match_number in (2, 3, 4, 5):
        _add_report(seeded_app, 1234, 'a', match_number=match_number, teleop_cell_made=5)
    assert not _team_stats(seeded_app, 1234)['unreliable']


def test_biobuzz_scouts_disagree_about_a_no_show(biobuzz_client, seeded_app):
    """One scout says no-show, another recorded scores: a tie means the robot played."""
    _add_report(seeded_app, 1234, 'a', teleop_cell_made=8)
    _add_report(seeded_app, 1234, 'b', teleop_cell_made=0, problems=['no_show'])
    stats = _team_stats(seeded_app, 1234)
    assert (stats['count'], stats['reports']) == (1, 2)
    assert stats['values']['teleop_cells'] == 8.0
    assert stats['flags'] == []

    _add_report(seeded_app, 1234, 'c', problems=['no_show'])      # now two of three say no-show
    stats = _team_stats(seeded_app, 1234)
    assert stats['values']['teleop_cells'] is None
    assert stats['flags'] == [{'label': 'No show', 'count': 1}]


# --- Connecting an AI (/connect) ---

def test_connect_page_needs_no_sign_in_and_fills_in_claudes_form(client):
    page = client.get('/connect', headers={'X-Forwarded-Proto': 'https', 'Host': 'scout.example'}).get_data(as_text=True)
    assert ('https://claude.ai/customize/connectors?modal=add-custom-connector&amp;connectorName=ScoutPro'
            '&amp;connectorUrl=https%3A%2F%2Fscout.example%2Fmcp') in page
    assert 'href="https://chatgpt.com/plugins"' in page
    assert 'data-copy="https://scout.example/mcp"' in page
    assert 'Send a lead mentor two things' in page


def test_connect_page_tells_a_scout_where_they_stand(authed_client, seeded_app):
    assert '<strong>testscout</strong>' in authed_client.get('/connect').get_data(as_text=True)
    with seeded_app.app_context():
        User.query.filter_by(username='testscout').one().email = 'scout@example.com'
        db.session.commit()
    page = authed_client.get('/connect').get_data(as_text=True)
    assert 'testscout is on the list' in page
    assert 'scout@example.com' not in page          # anyone can pick a name here, so never show the address


def test_leaderboard_shows_every_star_holder_and_the_scout_looking(authed_client, seeded_app):
    """Scouts level on fifth place all show, the signed-in scout shows wherever they stand,
    and everyone else waits behind the chevron."""
    import re
    with seeded_app.app_context():
        from web.extensions import db
        from web.models import Event, Match, Outcome, Team, User
        event, team = Event.query.first(), Team.query.filter_by(number=9771).first()
        reports = {'ann': 9, 'bob': 8, 'cy': 7, 'di': 6, 'ed': 5, 'flo': 5, 'gus': 2, 'testscout': 1}
        for name, count in reports.items():
            user = User.query.filter_by(username=name).first() or User(username=name)
            db.session.add(user)
            db.session.flush()
            for _ in range(count):
                match = Match(event_id=event.id, number=1000 + Match.query.count(), red_teams=[9771], blue_teams=[1234])
                db.session.add(match)
                db.session.flush()
                db.session.add(Outcome(match_id=match.id, team_id=team.id, user_id=user.id, scouting_data={}))
        db.session.commit()

    page = authed_client.get('/home').get_data(as_text=True)
    table = page[page.index('id="leaderboard-table"'):page.index('</table>')]
    rows = {re.search(r'<td>\d+</td>\s*<td>(\w+)', row).group(1): row for row in table.split('<tr')[2:]}
    hidden = {name for name, row in rows.items() if 'is-extra d-none' in row}
    assert hidden == {'gus'}
    assert 'leaderboard-me' in rows['testscout']
    assert 'show-more-chevron' in page and 'Show all 8 scouts' in page
