"""Lucky bots: teams ranked well above anything our scouts have seen from their robot."""
import pytest

from web.extensions import db
from web.models import Event, Match, Outcome, Team, User
from web.services.luck_service import LuckService

KEY = '2025mitraverse'      # the seeded event's key


@pytest.fixture
def field(seeded_app, fake_provider):
    """Eight teams ranked 1-8 in number order (101 first), each scouted in two
    matches. `scout(number, **answers)` sets what our scouts saw of a team; left
    alone, a team shoots as well as its rank says (101 best)."""
    with seeded_app.app_context():
        event, user = Event.query.first(), User.query.first()
        teams = [Team(league='frc', number=101 + i, name=f'Team {i}') for i in range(8)]
        event.teams.extend(teams)
        db.session.add_all(teams)
        for n in (2, 3):
            match = Match(event_id=event.id, number=n, red_teams=[t.number for t in teams[:4]],
                          blue_teams=[t.number for t in teams[4:]])
            db.session.add(match)
            db.session.flush()
            for i, team in enumerate(teams):
                db.session.add(Outcome(match_id=match.id, team_id=team.id, user_id=user.id,
                                       scouting_data={'teleop_balls': 5 - i // 2}))
        db.session.commit()
    fake_provider.rankings[KEY] = {101 + i: i + 1 for i in range(8)}

    def scout(number, **answers):
        with seeded_app.app_context():
            team = Team.query.filter_by(number=number).one()
            for outcome in Outcome.query.filter_by(team_id=team.id):
                outcome.scouting_data = answers
            db.session.commit()
    return scout


def lucky(app):
    with app.app_context():
        return LuckService.lucky_bots(Event.query.first())


def test_a_team_scouted_as_well_as_it_is_ranked_is_not_lucky(seeded_app, field):
    assert lucky(seeded_app) == {}


def test_a_high_rank_our_scouts_cannot_explain_is_lucky(seeded_app, field):
    field(102, teleop_balls=1)
    found = lucky(seeded_app)
    assert list(found) == [102]
    assert found[102] == {
        'rank': 2, 'ranked': 8, 'place': 8, 'judged': 8, 'at': 'Teleop fuel',
        'why': 'Ranked 2 of 8, but at best 8 of the 8 robots we have scouted (Teleop fuel)'}


def test_a_robot_good_at_anything_is_not_lucky(seeded_app, field):
    """Poor at scoring but the best defender there: the rank may be earned."""
    field(102, teleop_balls=1, teleop_defense=3)
    assert lucky(seeded_app) == {}


def test_a_low_ranked_team_is_not_lucky(seeded_app, field):
    field(105, teleop_balls=0)
    assert lucky(seeded_app) == {}


def test_one_scouted_match_is_not_enough(seeded_app, field):
    field(102, teleop_balls=1)
    with seeded_app.app_context():
        team = Team.query.filter_by(number=102).one()
        db.session.delete(Outcome.query.filter_by(team_id=team.id).first())
        db.session.commit()
    assert lucky(seeded_app) == {}


def test_rankings_are_read_once_then_come_from_the_cache(seeded_app, field, fake_provider):
    field(102, teleop_balls=1)
    assert list(lucky(seeded_app)) == [102] and list(lucky(seeded_app)) == [102]
    assert fake_provider.calls == ['get_event_rankings']


def test_no_rankings_yet_means_no_lucky_bots(seeded_app, field, fake_provider):
    field(102, teleop_balls=1)
    fake_provider.rankings.clear()
    assert lucky(seeded_app) == {}


def test_the_clover_shows_wherever_the_team_is_listed(authed_client, seeded_app, field):
    field(102, teleop_balls=1)
    assert authed_client.get('/scout/robots').get_data(as_text=True).count('class="lucky-mark"') == 1
    assert "data-lucky='[102]'" in authed_client.get('/scout/matches').get_data(as_text=True)
    assert 'Ranked 2 of 8' in authed_client.get('/teams/102').get_data(as_text=True)
    assert 'lucky-bot-badge' not in authed_client.get('/teams/101').get_data(as_text=True)
    with seeded_app.app_context():
        match_id = Match.query.filter_by(number=2).one().id
    assert authed_client.get(f'/matches/prep/{match_id}').get_data(as_text=True).count('class="lucky-mark"') == 2
    # Analytics lists it twice: among the robots still to scout, and in the table
    assert authed_client.get('/analytics/').get_data(as_text=True).count('class="lucky-mark"') == 2
