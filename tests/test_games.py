"""Every game definition, and the rules they all follow."""
import pytest
from sqlalchemy import event as sa_event

from web.extensions import db
from web.games import _DEFINITIONS, GameNotSetUp, get_definition
from web.games.fields import fields_in, fields_in_tabs
from web.models import Event, Game, Match, Outcome, Robot, Team, User
from web.services.game_stats_service import GameStatsService

DEFINITIONS = list(_DEFINITIONS.values())
by_name = pytest.mark.parametrize('definition', DEFINITIONS, ids=lambda d: d.NAME)


# --- The contract a definition must meet ---

@by_name
def test_definition_is_complete(definition):
    for part in ('NAME', 'ROBOT_SECTIONS', 'MATCH_TABS', 'PROBLEMS', 'counts_for_stats', 'METRICS',
                 'SUMMARY_GROUPS', 'DASHBOARD_COLUMNS', 'PREP_COLUMNS', 'HISTORY_COLUMNS'):
        assert hasattr(definition, part), f'{definition.NAME} is missing {part}'


@by_name
def test_field_keys_are_unique(definition):
    for fields in (fields_in(definition.ROBOT_SECTIONS), fields_in_tabs(definition.MATCH_TABS)):
        keys = [f['key'] for f in fields]
        assert len(keys) == len(set(keys))


@by_name
def test_columns_only_use_known_metrics(definition):
    metric_keys = {m['key'] for m in definition.METRICS}
    assert len(metric_keys) == len(definition.METRICS)
    used = {key for _title, keys in definition.SUMMARY_GROUPS for key in keys}
    used |= {key for key, _heading in definition.DASHBOARD_COLUMNS + definition.PREP_COLUMNS}
    assert used <= metric_keys


@by_name
def test_metrics_cope_with_blank_and_empty_rows(definition):
    for metric in definition.METRICS:
        metric['per_team']([])
        metric['per_team']([{}])


def test_game_without_a_definition_is_an_error():
    with pytest.raises(GameNotSetUp):
        get_definition(Game(name='Mystery Game', league='frc'))


def test_game_without_a_definition_shows_a_plain_message(authed_client, seeded_app, fake_provider):
    with seeded_app.app_context():
        Game.query.first().name = 'Mystery Game'
        db.session.commit()
    resp = authed_client.get('/analytics/')
    assert resp.status_code == 503
    assert b'Mystery Game isn&#39;t set up for scouting yet' in resp.data


# --- Rebuilt: data saved by the old hard-coded forms still displays ---

def _old_rebuilt_data(app):
    with app.app_context():
        team = Team.query.filter_by(number=1234).first()
        game, match, user = Game.query.first(), Match.query.first(), User.query.first()
        db.session.add(Robot(team_id=team.id, game_id=game.id, scouting_data={
            'drive_system': 'swerve', 'ground_intake': True,
            'shooter_system': 'turret', 'climb': 'L2'}))
        db.session.add(Outcome(match_id=match.id, team_id=team.id, user_id=user.id, scouting_data={
            'auton_balls': 2, 'auton_climb': 0, 'teleop_balls': 4,
            'teleop_defense': 3, 'teleop_climb': None}))
        db.session.commit()
        return match.id


def test_rebuilt_old_data_on_team_page(authed_client, seeded_app, fake_provider):
    _old_rebuilt_data(seeded_app)
    page = authed_client.get('/teams/1234').get_data(as_text=True)
    for text in ('Swerve', 'Turret', 'Intake', 'Climb: L2', 'T-Fuel', 'Based on 1 match'):
        assert text in page


def test_rebuilt_old_data_in_stats(authed_client, seeded_app):
    _old_rebuilt_data(seeded_app)
    with seeded_app.app_context():
        event = Event.query.first()
        team = Team.query.filter_by(number=1234).first()
        values = GameStatsService.event_stats(event, get_definition(event.game))['teams'][team.id]['values']
    assert values['auto_fuel'] == 2
    assert values['teleop_fuel'] == 4
    assert values['auto_climb'] is None          # zeros and blanks aren't averaged in
    assert values['defense_freq'] == 100
    assert values['defense_strength'] == 3


def test_rebuilt_forms_reload_old_answers(authed_client, seeded_app):
    match_id = _old_rebuilt_data(seeded_app)
    robot_form = authed_client.get('/scout/robot/1234').get_data(as_text=True)
    assert 'id="f-ground_intake-yes"\n       value="yes" autocomplete="off" checked' in robot_form
    assert 'id="f-climb-L2"\n       value="L2" autocomplete="off" checked' in robot_form
    match_form = authed_client.get(f'/scout/match/{match_id}/team/1234').get_data(as_text=True)
    assert 'id="f-teleop_balls-4"\n       value="4" autocomplete="off" checked' in match_form
    assert 'id="f-auton_climb-0"\n       value="0" autocomplete="off" checked' in match_form


def test_rebuilt_match_form_saves_zero_as_zero(authed_client, seeded_app):
    with seeded_app.app_context():
        match_id = Match.query.first().id
    authed_client.post(f'/scout/match/{match_id}/team/1234',
                       data={'auton_balls': '0', 'teleop_balls': '5', 'teleop_defense': '0'})
    with seeded_app.app_context():
        data = Outcome.query.one().scouting_data
    assert data == {'auton_balls': 0, 'auton_climb': None, 'teleop_balls': 5,
                    'teleop_defense': 0, 'teleop_climb': None}


# --- No page's query count grows with the size of the event ---

MAX_QUERIES = 10


def test_pages_stay_within_the_query_budget(authed_client, seeded_app, fake_provider):
    with seeded_app.app_context():
        event, user = Event.query.first(), User.query.first()
        teams = [Team(league='frc', number=100 + i, name=f'Team {i}') for i in range(12)]
        event.teams.extend(teams)
        db.session.add_all(teams)
        db.session.flush()
        for n in range(2, 32):
            six = [teams[(n + i) % 12] for i in range(6)]
            match = Match(event_id=event.id, number=n, red_teams=[t.number for t in six[:3]],
                          blue_teams=[t.number for t in six[3:]])
            db.session.add(match)
            db.session.flush()
            db.session.add(Outcome(match_id=match.id, team_id=six[0].id, user_id=user.id,
                                   scouting_data={'teleop_balls': 3}))
        db.session.commit()
        match_id = Match.query.filter_by(number=5).first().id
        counted = []
        sa_event.listen(db.engine, 'before_cursor_execute', lambda *args: counted.append(1))

    pages = ['/home', '/scout/matches', f'/scout/match/{match_id}', f'/scout/match/{match_id}/team/105',
             '/scout/robots', '/scout/robot/105', '/matches/prep', f'/matches/prep/{match_id}',
             '/teams/105', '/analytics/']
    for url in pages:
        counted.clear()
        assert authed_client.get(url).status_code == 200, url
        assert len(counted) <= MAX_QUERIES, f'{url} ran {len(counted)} queries'
