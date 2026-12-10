import pytest

from web.extensions import db
from web.models import Game, Team, Event, Match, Robot, Outcome, User
from web.services.robot_service import RobotService
from web.services.outcome_service import OutcomeService
from web.services.analytics_service import AnalyticsService
from web.services.admin_service import AdminService


@pytest.fixture
def ctx(app):
    with app.app_context():
        team = Team(league='frc', number=9771, name='FPRO')
        game = Game(name='Rebuilt', league='frc', score_config=[])
        db.session.add_all([team, game])
        db.session.commit()

        event = Event(game_id=game.id, name='Test Event')
        event.teams.append(team)
        db.session.add(event)
        db.session.commit()

        user = User(username='scout1')
        db.session.add(user)
        db.session.commit()

        match = Match(event_id=event.id, number=1, red_teams=[9771], blue_teams=[1234])
        db.session.add(match)
        db.session.commit()

        yield {
            'team': team, 'game': game, 'event': event,
            'user': user, 'match': match,
        }


# --- Robot Service ---

def test_save_and_get_robot(ctx):
    data = {'drive_system': 'swerve', 'ground_intake': True}
    robot = RobotService.save_robot(ctx['team'].id, ctx['game'].id, data)
    assert robot.scouting_data['drive_system'] == 'swerve'

    fetched = RobotService.get_robot(ctx['team'].id, ctx['game'].id)
    assert fetched.id == robot.id


def test_save_robot_upsert(ctx):
    RobotService.save_robot(ctx['team'].id, ctx['game'].id, {'drive_system': 'tank'})
    RobotService.save_robot(ctx['team'].id, ctx['game'].id, {'drive_system': 'swerve'})
    robot = RobotService.get_robot(ctx['team'].id, ctx['game'].id)
    assert robot.scouting_data['drive_system'] == 'swerve'
    assert Robot.query.count() == 1


def test_scouted_status(ctx):
    status = RobotService.get_scouted_status(ctx['event'].id, ctx['game'].id)
    assert status[ctx['team'].id] is False

    RobotService.save_robot(ctx['team'].id, ctx['game'].id, {'drive_system': 'swerve'})
    status = RobotService.get_scouted_status(ctx['event'].id, ctx['game'].id)
    assert status[ctx['team'].id] is True


# --- Outcome Service ---

def test_save_and_get_outcome(ctx):
    data = {'auton_balls': 3, 'teleop_balls': 4}
    outcome = OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, data)
    assert outcome.scouting_data['auton_balls'] == 3

    fetched = OutcomeService.get_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id)
    assert fetched.id == outcome.id


def test_save_outcome_upsert(ctx):
    OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, {'auton_balls': 1})
    OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, {'auton_balls': 5})
    outcome = OutcomeService.get_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id)
    assert outcome.scouting_data['auton_balls'] == 5
    assert Outcome.query.count() == 1


def test_event_scout_counts(ctx):
    OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, {'auton_balls': 3})
    counts = OutcomeService.get_event_scout_counts(ctx['event'].id)
    assert counts == {ctx['match'].id: {ctx['team'].number: 1}}


def test_scout_leaderboard_ranks_and_gold_stars(ctx):
    """Five stars for first place, four for second; scouts level on reports share a place."""
    reports = {'scout1': 3, 'amy': 2, 'ben': 2, 'cat': 1}
    for name, count in reports.items():
        user = User.query.filter_by(username=name).first() or User(username=name)
        db.session.add(user)
        db.session.flush()
        for _ in range(count):
            match = Match(event_id=ctx['event'].id, number=Match.query.count() + 1,
                          red_teams=[9771], blue_teams=[1234])
            db.session.add(match)
            db.session.flush()
            db.session.add(Outcome(match_id=match.id, team_id=ctx['team'].id, user_id=user.id, scouting_data={}))
    db.session.commit()

    rows = OutcomeService.get_event_scout_leaderboard(ctx['event'].id)
    assert [(r['username'], r['rank'], r['stars']) for r in rows] == [
        ('scout1', 1, 5), ('amy', 2, 4), ('ben', 2, 4), ('cat', 4, 2)]
    assert rows[0]['user_id'] == ctx['user'].id


# --- Analytics Service ---

def test_get_unscouted_robots(ctx):
    unscouted = AnalyticsService.get_unscouted_robots(ctx['event'])
    assert [t.number for t in unscouted] == [9771]

    RobotService.save_robot(ctx['team'].id, ctx['game'].id, {'drive_system': 'swerve'})
    assert AnalyticsService.get_unscouted_robots(ctx['event']) == []


def test_get_unscouted_matches(ctx):
    other = Team(league='frc', number=1234, name='Other')
    db.session.add(other)
    db.session.commit()

    gaps = AnalyticsService.get_unscouted_matches(ctx['event'])
    assert [(g['scouted'], g['total']) for g in gaps] == [(0, 2)]
    assert [t.number for t in gaps[0]['unscouted_teams']] == [9771, 1234]

    OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, {'auton_balls': 3})
    gaps = AnalyticsService.get_unscouted_matches(ctx['event'])
    assert [(g['scouted'], g['total']) for g in gaps] == [(1, 2)]
    assert [t.number for t in gaps[0]['unscouted_teams']] == [1234]

    OutcomeService.save_outcome(ctx['match'].id, other.id, ctx['user'].id, {'auton_balls': 1})
    assert AnalyticsService.get_unscouted_matches(ctx['event']) == []


def test_get_team_outcomes_in_match_order(ctx):
    later = Match(event_id=ctx['event'].id, number=2, red_teams=[9771], blue_teams=[1234])
    db.session.add(later)
    db.session.commit()
    OutcomeService.save_outcome(later.id, ctx['team'].id, ctx['user'].id, {'auton_balls': 1})
    OutcomeService.save_outcome(ctx['match'].id, ctx['team'].id, ctx['user'].id, {'auton_balls': 3})

    outcomes = AnalyticsService.get_team_outcomes(ctx['team'].id, ctx['event'].id)
    assert [o.match.number for o in outcomes] == [1, 2]


# --- Admin Service ---

def test_create_match(ctx):
    match = AdminService.create_match(ctx['event'].id, 99, [9771], [1234])
    assert match.number == 99
    assert match.red_teams == [9771]


def test_update_match(ctx):
    AdminService.update_match(ctx['match'].id, red_teams=[1111, 2222, 3333])
    match = db.session.get(Match, ctx['match'].id)
    assert match.red_teams == [1111, 2222, 3333]


def test_add_team(ctx):
    team = AdminService.add_team('frc', 9999, name='NewBot')
    assert team.number == 9999
    # Adding again returns existing
    same = AdminService.add_team('frc', 9999)
    assert same.id == team.id


def test_add_team_same_number_other_league(ctx):
    frc = AdminService.add_team('frc', 9999)
    ftc = AdminService.add_team('ftc', 9999)
    assert frc.id != ftc.id
