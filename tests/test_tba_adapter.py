"""TBAAdapter: recorded TBA payloads -> canonical shapes."""
from collections import Counter
from datetime import date

import pytest

from web.providers import get_provider
from web.providers.base import FINAL, PLAYOFF, QUAL, ExtTeam, ExtVideo, NullProvider
from web.providers.tba import TBAAdapter
from web.services.cache_service import CacheService
from tests.tba_fixtures import (
    EVENT_KEY, OTHER_TEAM, OUR_TEAM, YEAR, load, mid_event_matches, tba_fixtures,
)

MATCHES = f'/event/{EVENT_KEY}/matches'


@pytest.fixture
def tba(app):
    with app.app_context():
        yield TBAAdapter()


def test_get_event(tba):
    with tba_fixtures():
        event = tba.get_event(EVENT_KEY)
    assert event.key == EVENT_KEY
    assert event.name == 'FIM District Traverse City Event presented by Cone Drive'
    assert event.short_name == 'Traverse City'
    assert (event.city, event.state_prov) == ('Traverse City', 'MI')
    assert event.start_date == date(2026, 3, 19)
    assert event.end_date == date(2026, 3, 21)


def test_get_team_events(tba):
    with tba_fixtures() as calls:
        events = tba.get_team_events(OUR_TEAM, YEAR)
    assert calls == [f'/team/frc{OUR_TEAM}/events/{YEAR}']
    assert [e.key for e in events] == ['2026arc', '2026mibig', '2026micmp1', '2026mitvc']
    assert events[1].short_name == 'Ferris State'
    assert events[1].start_date == date(2026, 4, 9)


def test_get_event_teams(tba):
    with tba_fixtures():
        teams = tba.get_event_teams(EVENT_KEY)
    assert len(teams) == 38
    assert ExtTeam(number=OUR_TEAM, name='FPRO') in teams


def test_get_event_matches(tba):
    with tba_fixtures():
        matches = tba.get_event_matches(EVENT_KEY)

    assert Counter(m.level for m in matches) == {QUAL: 76, PLAYOFF: 13, FINAL: 2}
    assert Counter(m.level_raw for m in matches) == {'qm': 76, 'sf': 13, 'f': 2}
    assert all(m.completed for m in matches)
    # Play order: earliest first
    assert [m.actual_time for m in matches] == sorted(m.actual_time for m in matches)

    qm1 = matches[0]
    assert qm1.key == '2026mitvc_qm1'
    assert (qm1.number, qm1.set_number) == (1, 1)
    assert qm1.red == [3688, 7808, 6569]
    assert qm1.blue == [5504, 9542, 4835]
    assert qm1.actual_time == 1774019666
    assert qm1.scheduled_time == 1774018800
    assert qm1.label == 'Qual 1'
    assert qm1.videos == [ExtVideo(url='https://www.youtube.com/watch?v=nLTOTKExM9E')]


def test_unplayed_matches_are_not_completed(tba):
    with tba_fixtures(overrides={MATCHES: mid_event_matches(played_through=40)}):
        matches = {m.key: m for m in tba.get_event_matches(EVENT_KEY)}
    assert sum(m.completed for m in matches.values()) == 40
    upcoming = matches['2026mitvc_qm41']
    assert not upcoming.completed
    assert upcoming.actual_time is None
    assert upcoming.scheduled_time == 1774044360   # TBA's predicted_time


def test_completed_by_winner_alone_and_scheduled_time_fallback(tba):
    raw = [m for m in load(MATCHES) if m['key'] == '2026mitvc_qm1']
    raw[0].update(actual_time=None, predicted_time=None, winning_alliance='red')
    with tba_fixtures(overrides={MATCHES: raw}):
        match, = tba.get_event_matches(EVENT_KEY)
    assert match.completed
    assert match.scheduled_time == raw[0]['time']


def test_non_youtube_videos_are_dropped(tba):
    raw = [m for m in load(MATCHES) if m['key'] == '2026mitvc_qm1']
    raw[0]['videos'] = [{'type': 'tba', 'key': 'x'}, {'type': 'youtube', 'key': 'abc'}]
    with tba_fixtures(overrides={MATCHES: raw}):
        match, = tba.get_event_matches(EVENT_KEY)
    assert match.videos == [ExtVideo(url='https://www.youtube.com/watch?v=abc')]


def test_get_event_rankings(tba):
    with tba_fixtures():
        rankings = tba.get_event_rankings(EVENT_KEY)
    assert len(rankings) == 38
    assert rankings[OUR_TEAM] == 30
    assert rankings[OTHER_TEAM] == 1


def test_get_event_standings_use_tbas_own_column_names(tba):
    with tba_fixtures():
        standings = tba.get_event_standings(EVENT_KEY)
        assert tba.get_event_ratings(EVENT_KEY) == {}
    best = standings[OTHER_TEAM]
    assert len(standings) == 38 and standings[OUR_TEAM].rank == 30
    assert (best.rank, best.wins, best.losses, best.ties, best.played) == (1, 12, 0, 0, 12)
    assert (best.ranking_points, best.avg_score) == (4.0, 219.08)
    assert best.extras == {'Avg Auto Fuel': 36.92, 'Avg Tower': 2.08}


def test_get_team_event_statuses(tba):
    with tba_fixtures():
        statuses = tba.get_team_event_statuses(OUR_TEAM, YEAR)
    assert [(s.event.key, s.rank) for s in statuses] == [
        ('2026arc', 74), ('2026mibig', 11), ('2026micmp1', 30), ('2026mitvc', 30),
    ]


def test_status_without_ranking_has_no_rank(tba):
    with tba_fixtures(overrides={f'/team/frc{OUR_TEAM}/event/2026arc/status': {'qual': None}}):
        statuses = tba.get_team_event_statuses(OUR_TEAM, YEAR)
    assert statuses[0].rank is None


def test_get_team_event_matches(tba):
    with tba_fixtures() as calls:
        matches = tba.get_team_event_matches(OUR_TEAM, '2026micmp1')
    assert calls == [f'/team/frc{OUR_TEAM}/event/2026micmp1/matches']
    assert all(OUR_TEAM in m.red + m.blue for m in matches)
    assert [m.label for m in matches[-3:]] == ['SF 13', 'F 1', 'F 1-2']
    assert all(m.videos[0].url.startswith('https://www.youtube.com/watch?v=')
               for m in matches if m.videos)


@pytest.mark.parametrize('level,number,set_number,label', [
    ('qm', 12, 1, 'Qual 12'),
    ('sf', 1, 2, 'SF 2'),
    ('sf', 2, 2, 'SF 2-2'),
    ('qf', 3, 4, 'QF 4-3'),
    ('f', 1, 1, 'F 1'),
    ('f', 3, 1, 'F 1-3'),
    ('ef', 1, 0, 'EF 1'),
    ('xx', 1, 0, 'XX 1'),
])
def test_match_labels(level, number, set_number, label):
    assert TBAAdapter._label(level, number, set_number) == label


def test_team_numbers_and_links(tba):
    assert TBAAdapter._team_number('frc9771') == 9771
    assert TBAAdapter._team_number('frc9771B') == 9771
    assert tba.team_url(9771) == 'https://www.thebluealliance.com/team/9771'
    assert tba.season_for_event('2026mitvc') == 2026
    assert tba.season_for_event('worlds') is None
    assert tba.season_for_event(None) is None


def test_failures_return_empty_values(tba):
    """An endpoint with no fixture answers 404."""
    with tba_fixtures():
        assert tba.get_event('2026nope') is None
        assert tba.get_team_events(1, YEAR) == []
        assert tba.get_event_teams('2026nope') == []
        assert tba.get_event_matches('2026nope') == []
        assert tba.get_event_rankings('2026nope') == {}
        assert tba.get_team_event_statuses(1, YEAR) == []
        assert tba.get_team_event_matches(1, '2026nope') == []


def test_no_api_key_makes_no_requests(app, tba):
    app.config['TBA_API_KEY'] = None
    assert not tba.configured
    with tba_fixtures() as calls:
        assert tba.get_event(EVENT_KEY) is None
        assert tba.get_event_matches(EVENT_KEY) == []
    assert calls == []


# --- get_provider / caching ---

def test_frc_provider_is_tba_and_cached(app):
    CacheService.clear()
    with app.app_context(), tba_fixtures() as calls:
        provider = get_provider('frc')
        assert provider.display_name == 'The Blue Alliance'
        assert provider.configured
        first = provider.get_event_rankings(EVENT_KEY)
        assert get_provider('frc').get_event_rankings(EVENT_KEY) == first
        assert len(calls) == 1

        get_provider('frc', cached=False).get_event_rankings(EVENT_KEY)
        assert len(calls) == 2
    CacheService.clear()


def test_league_without_a_provider(app, no_ftc_provider):
    provider = get_provider('ftc')
    assert isinstance(provider, NullProvider)
    assert not provider.available
    assert provider.get_event_matches('anything') == []
    assert provider.get_event_rankings('anything') == {}
    assert provider.team_url(1) is None
