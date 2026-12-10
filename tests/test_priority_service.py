import pytest

from web.extensions import db
from web.models import Event, Game, Match
from web.providers.base import QUAL, ExtMatch
from web.services.cache_service import CacheService
from web.services.priority_service import PriorityService


OUR = 9771


EVENT_KEY = '2026worlds'


@pytest.fixture
def ctx(app, fake_provider):
    with app.app_context():
        game = Game(name='Rebuilt', league='frc', score_config=[])
        db.session.add(game)
        db.session.commit()

        event = Event(game_id=game.id, name='Worlds', external_key='2026worlds')
        db.session.add(event)
        db.session.commit()

        # M1: already played (our alliance = 1111/2222, opponents = 3333/4444)
        m1 = Match(event_id=event.id, number=1,
                   red_teams=[OUR, 1111, 2222], blue_teams=[3333, 4444, 5555],
                   external_key='2026worlds_qm1')
        # M2: future (partners = 6666/7777, opponents = 8888/9999)
        m2 = Match(event_id=event.id, number=2,
                   red_teams=[OUR, 6666, 7777], blue_teams=[8888, 9999, 1010],
                   external_key='2026worlds_qm2')
        # M3: future, team 3333 re-appears but as partner this time
        m3 = Match(event_id=event.id, number=3,
                   red_teams=[2020, 3030, 4040], blue_teams=[OUR, 3333, 5050],
                   external_key='2026worlds_qm3')
        # Match we aren't in
        m4 = Match(event_id=event.id, number=4,
                   red_teams=[1, 2, 3], blue_teams=[4, 5, 6],
                   external_key='2026worlds_qm4')
        db.session.add_all([m1, m2, m3, m4])
        db.session.commit()
        yield {'event': event, 'm1': m1, 'm2': m2, 'm3': m3, 'provider': fake_provider}


def _played(provider, completed_keys=(), times=None):
    """Set what the provider reports: completed_keys are played; times maps key -> scheduled_time."""
    times = times or {}
    provider.event_matches[EVENT_KEY] = [
        ExtMatch(
            key=f'{EVENT_KEY}_qm{n}', level=QUAL, level_raw='qm', number=n,
            completed=f'{EVENT_KEY}_qm{n}' in completed_keys,
            actual_time=1000 if f'{EVENT_KEY}_qm{n}' in completed_keys else None,
            scheduled_time=times.get(f'{EVENT_KEY}_qm{n}'),
        )
        for n in (1, 2, 3, 4)
    ]


def test_priority_teams_excludes_completed_match(ctx):
    _played(ctx['provider'], completed_keys=['2026worlds_qm1'])
    roles = PriorityService.get_priority_teams(ctx['event'], OUR)

    # M1 is done, so 1111/2222/3333/4444/5555 are NOT priority via M1.
    # M2 partners: 6666, 7777; opponents: 8888, 9999, 1010.
    # M3 partners: 3333, 5050; opponents: 2020, 3030, 4040.
    assert roles[6666] == 'A'
    assert roles[7777] == 'A'
    assert roles[8888] == 'O'
    assert roles[1010] == 'O'
    assert roles[3333] == 'A'  # partner in future M3, even though they played against us in past M1
    assert roles[5050] == 'A'
    assert roles[2020] == 'O'
    assert OUR not in roles
    assert 1111 not in roles  # only seen in completed M1
    assert 4444 not in roles


def test_priority_teams_partner_beats_opponent_when_both(ctx):
    # Make M3 so 8888 (opponent in M2) is also a partner
    ctx['m3'].blue_teams = [OUR, 8888, 5050]
    db.session.commit()
    _played(ctx['provider'])
    roles = PriorityService.get_priority_teams(ctx['event'], OUR)
    assert roles[8888] == 'A'


def test_priority_teams_empty_when_no_team_number(ctx):
    _played(ctx['provider'])
    assert PriorityService.get_priority_teams(ctx['event'], None) == {}


def test_priority_teams_without_external_key_treats_all_as_future(ctx):
    # No external event key → no completed info → every match of ours contributes
    _played(ctx['provider'], completed_keys=['2026worlds_qm1'])
    ctx['event'].external_key = None
    db.session.commit()
    roles = PriorityService.get_priority_teams(ctx['event'], OUR)
    # Now M1 partners (1111, 2222) and opponents (3333, 4444, 5555) are all in
    assert roles[1111] == 'A'
    assert roles[4444] == 'O'
    assert roles[3333] == 'A'  # partner in M3 overrides opponent in M1
    assert ctx['provider'].calls == []


def test_next_match_skips_completed(ctx):
    _played(ctx['provider'], completed_keys=['2026worlds_qm1'],
            times={'2026worlds_qm2': 1234567890})
    result = PriorityService.get_next_match(ctx['event'], OUR)
    assert result['match'].number == 2
    assert result['predicted_time'] == 1234567890


def test_next_match_none_when_all_done(ctx):
    _played(ctx['provider'],
            completed_keys=['2026worlds_qm1', '2026worlds_qm2', '2026worlds_qm3'])
    assert PriorityService.get_next_match(ctx['event'], OUR) is None


def test_completed_keys_empty_when_provider_has_nothing(ctx):
    # A provider that fails returns [] — nothing is treated as played
    assert PriorityService.get_completed_match_keys(ctx['event']) == set()
    assert PriorityService.get_next_match(ctx['event'], OUR)['match'].number == 1


# --- Who to scout next ---

def _scouted(*numbers, matches=2):
    """Scout counts ({match id: {team: scouts}}) with each team reported on in `matches` matches."""
    return {1000 + n: {number: 1 for number in numbers} for n in range(matches)}


def _watch_3333_before_we_meet(ctx):
    """We meet 3333 in match 6: match 4 is a chance to watch it first, match 7 comes too late."""
    ctx['m3'].number = 6
    m4 = Match.query.filter_by(event_id=ctx['event'].id, number=4).one()
    m4.red_teams = [3333, 2, 3]
    m7 = Match(event_id=ctx['event'].id, number=7, red_teams=[3333, 111, 222],
               blue_teams=[333, 444, 555], external_key='2026worlds_qm7')
    db.session.add(m7)
    db.session.commit()
    _played(ctx['provider'], completed_keys=['2026worlds_qm1'])
    return m4, m7


def test_plan_tiers_thin_teams_we_still_play_above_other_thin_teams(ctx):
    _played(ctx['provider'], completed_keys=['2026worlds_qm1'])
    counts = {ctx['m1'].id: {3333: 1, 4444: 3}, ctx['m2'].id: {6666: 1}, 99: {6666: 1, 4444: 1}}
    plan = PriorityService.scouting_plan(ctx['event'], OUR, counts)

    teams = plan['teams']
    assert plan['target'] == 2
    assert teams[OUR] == {'reports': 0, 'tier': None, 'role': None, 'meet_in': None}   # never our own priority
    assert teams[8888] == {'reports': 0, 'tier': 1, 'role': 'O', 'meet_in': 2}
    assert teams[3333] == {'reports': 1, 'tier': 1, 'role': 'A', 'meet_in': 3}
    # Enough reports: still a partner, no longer a priority
    assert teams[6666] == {'reports': 2, 'tier': None, 'role': 'A', 'meet_in': 2}
    assert teams[1111] == {'reports': 0, 'tier': 2, 'role': None, 'meet_in': None}
    # Three scouts on one match are one report
    assert teams[4444]['reports'] == 2 and teams[4444]['tier'] is None


def test_plan_puts_a_chance_to_watch_a_team_we_play_before_an_earlier_thin_match(ctx):
    m4, m7 = _watch_3333_before_we_meet(ctx)
    plan = PriorityService.scouting_plan(ctx['event'], OUR, {})

    # Match 1 is played. Our own matches and match 7 only have thin teams in them.
    assert plan['matches'] == {ctx['m2'].id: 2, m4.id: 1, ctx['m3'].id: 2, m7.id: 2}
    assert (plan['next']['match'].number, plan['next']['tier']) == (4, 1)      # not match 2
    assert plan['next']['teams'] == [{'number': 3333, 'reports': 0, 'tier': 1, 'role': 'A', 'meet_in': 6}]
    assert not plan['caught_up']


def test_plan_stops_asking_for_a_team_we_play_once_it_has_enough_reports(ctx):
    m4, _ = _watch_3333_before_we_meet(ctx)
    plan = PriorityService.scouting_plan(ctx['event'], OUR, _scouted(3333))

    assert plan['matches'][m4.id] == 2                  # 2 and 3 are still thin
    assert (plan['next']['match'].number, plan['next']['tier']) == (2, 2)
    assert 3333 not in [t['number'] for t in plan['next']['teams']]


def test_plan_is_caught_up_when_no_team_left_to_play_is_thin(ctx):
    _played(ctx['provider'], completed_keys=['2026worlds_qm1', '2026worlds_qm2', '2026worlds_qm3'])
    plan = PriorityService.scouting_plan(ctx['event'], OUR, _scouted(1, 2, 3, 4, 5, 6))
    assert (plan['matches'], plan['next'], plan['caught_up']) == ({}, None, True)
    assert plan['teams'][1111]['tier'] == 2             # thin, but it has no match left to watch

    _played(ctx['provider'], completed_keys=[f'2026worlds_qm{n}' for n in (1, 2, 3, 4)])
    CacheService.clear()
    assert not PriorityService.scouting_plan(ctx['event'], OUR, {})['caught_up']    # nothing left to play


def test_plan_without_a_home_team_only_knows_thin_teams(ctx):
    _played(ctx['provider'])
    plan = PriorityService.scouting_plan(ctx['event'], None, {})
    assert {team['tier'] for team in plan['teams'].values()} == {2}
    assert (plan['next']['match'].number, plan['next']['tier']) == (1, 2)


def test_provider_result_is_cached(ctx):
    _played(ctx['provider'])
    PriorityService.get_completed_match_keys(ctx['event'])
    PriorityService.get_priority_teams(ctx['event'], OUR)
    PriorityService.get_next_match(ctx['event'], OUR)
    assert ctx['provider'].calls == ['get_event_matches']
