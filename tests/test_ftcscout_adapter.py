"""FTCScoutAdapter: recorded FTCScout payloads -> canonical shapes, and an
FTC event imported end to end through it."""
from collections import Counter
from datetime import date

import pytest

from web.extensions import db
from web.leagues import FTC
from web.models import Event, Game, Match, Team, User
from web.providers import get_provider
from web.providers.base import PLAYOFF, QUAL, ExtTeam
from web.providers.ftcscout import FTCScoutAdapter
from web.services.cache_service import CacheService
from web.services.import_service import ImportService
from web.services.priority_service import PriorityService
from web.services.team_summary_service import TeamSummaryService
from tests.ftcscout_fixtures import (
    GRAPHQL, OTHER_TEAM, OUR_TEAM, PLAYED_EVENT, SEASON, UPCOMING_EVENT,
    ftcscout_fixtures, load,
)

PLAYED_MATCHES = '/events/2026/USMIHOQ2/matches'


@pytest.fixture
def ftc(app):
    CacheService.clear()
    with app.app_context():
        yield FTCScoutAdapter()
    CacheService.clear()


@pytest.fixture
def biobuzz(ftc):
    game = Game(name='BioBuzz', league=FTC, score_config=[])
    db.session.add(game)
    db.session.commit()
    return game


def test_registered_for_ftc(ftc):
    provider = get_provider(FTC)
    assert provider.available and provider.configured
    assert provider.display_name == 'FTCScout'
    assert not provider.supports_videos
    assert provider.team_url(OUR_TEAM) == 'https://ftcscout.org/teams/39391'


def test_event_keys(ftc):
    assert ftc.season_for_event(UPCOMING_EVENT) == SEASON
    for bad in ('2026mitvc', 'USMIPEQ', '2026:', '', None):
        assert ftc.season_for_event(bad) is None
        with ftcscout_fixtures() as calls:
            assert ftc.get_event(bad) is None
            assert ftc.get_event_teams(bad) == []
            assert ftc.get_event_matches(bad) == []
            assert ftc.get_event_rankings(bad) == {}
        assert calls == []      # not one of our keys: no request made


def test_get_event(ftc):
    with ftcscout_fixtures() as calls:
        event = ftc.get_event(UPCOMING_EVENT)
    assert calls == ['/events/2026/USMIPEQ']
    assert event.key == UPCOMING_EVENT
    assert event.name == 'Pellston Qualifier'
    assert (event.city, event.state_prov) == ('Pellston', 'MI')
    assert (event.start_date, event.end_date) == (date(2026, 12, 4), date(2026, 12, 5))


def test_get_event_unknown(ftc):
    with ftcscout_fixtures():
        assert ftc.get_event('2026:NOPE') is None


def test_get_event_teams_have_names(ftc):
    with ftcscout_fixtures() as calls:
        teams = ftc.get_event_teams(UPCOMING_EVENT)
    assert calls == [GRAPHQL]       # one request for numbers and names
    assert len(teams) == 37
    assert ExtTeam(number=OUR_TEAM, name='FPROTO') in teams


def test_get_event_teams_without_graphql(ftc):
    with ftcscout_fixtures(graphql_down=True):
        teams = ftc.get_event_teams(UPCOMING_EVENT)
    assert len(teams) == 37
    assert ExtTeam(number=OUR_TEAM, name=None) in teams


def test_get_event_matches(ftc):
    with ftcscout_fixtures():
        matches = ftc.get_event_matches(PLAYED_EVENT)

    assert Counter(m.level for m in matches) == {QUAL: 25, PLAYOFF: 6}
    assert Counter(m.level_raw for m in matches) == {'Quals': 25, 'DoubleElim': 6}
    assert all(m.completed for m in matches)
    assert all(len(m.red) == 2 and len(m.blue) == 2 for m in matches)
    assert not any(m.videos for m in matches)
    assert len({m.key for m in matches}) == len(matches)
    # Play order: earliest first
    assert [m.actual_time for m in matches] == sorted(m.actual_time for m in matches)
    assert [m.number for m in matches if m.level == QUAL] == list(range(1, 26))

    first = matches[0]
    assert first.key == '2026:USMIHOQ2:1'
    assert first.label == 'Qual 1'
    assert (first.red, first.blue) == ([28221, 17770], [5663, 15357])   # station order
    assert first.scheduled_time == 1795279500       # 2026-11-21T16:45:00Z
    assert first.actual_time == 1795280387

    last = matches[-1]
    assert (last.key, last.number, last.set_number) == ('2026:USMIHOQ2:26001', 1, 6)
    assert [m.label for m in matches[25:]] == [f'Playoff {n}' for n in range(1, 7)]


def test_get_event_matches_before_schedule_is_posted(ftc):
    with ftcscout_fixtures():
        assert ftc.get_event_matches(UPCOMING_EVENT) == []


def test_unplayed_match(ftc):
    raw = load(PLAYED_MATCHES)
    for m in raw:
        if m['id'] > 10:
            m.update(hasBeenPlayed=False, actualStartTime=None)
    with ftcscout_fixtures({PLAYED_MATCHES: raw}):
        matches = ftc.get_event_matches(PLAYED_EVENT)
    qual_11 = next(m for m in matches if m.level == QUAL and m.number == 11)
    assert not qual_11.completed
    assert qual_11.actual_time is None and qual_11.scheduled_time
    assert sum(m.completed for m in matches) == 10


def test_match_labels():
    label = FTCScoutAdapter._label
    assert label('Quals', 12, 0) == 'Qual 12'
    assert label('DoubleElim', 1, 3) == 'Playoff 3'
    assert label('Semis', 2, 1) == 'SF 1-2'
    assert label('Finals', 1, 0) == 'Final 1'


def test_get_event_rankings(ftc):
    with ftcscout_fixtures():
        rankings = ftc.get_event_rankings(PLAYED_EVENT)
        assert ftc.get_event_rankings(UPCOMING_EVENT) == {}     # nobody has played
    assert len(rankings) == 20
    assert rankings[OTHER_TEAM] == 2
    assert sorted(rankings.values()) == list(range(1, 21))


def test_standings_and_ratings_from_one_request_per_event(ftc):
    """The recorded payloads leave the score breakdowns out, so this one puts back
    what FTCScout sends for FPROTO at Pellston."""
    teams = load(f'/events/{SEASON}/USMIHOQ2/teams')
    teams[0]['stats'].update(
        avg={'totalPointsNp': 77.6, 'autoPoints': 28, 'dcPoints': 49.6, 'tips': 2.8},
        opr={'totalPointsNp': 43.07, 'autoPoints': 16.49, 'dcPoints': 26.58, 'tips': 1.74})
    number, stats = teams[0]['teamNumber'], teams[0]['stats']
    with ftcscout_fixtures({f'/events/{SEASON}/USMIHOQ2/teams': teams}) as calls:
        standings = ftc.get_event_standings(PLAYED_EVENT)
        ratings = ftc.get_event_ratings(PLAYED_EVENT)
        assert ftc.get_event_standings(UPCOMING_EVENT) == {}
    assert calls.count(f'/events/{SEASON}/USMIHOQ2/teams') == 2
    assert len(standings) == 20

    standing = standings[number]
    assert (standing.rank, standing.wins, standing.played) == \
        (stats['rank'], stats['wins'], stats['qualMatchesPlayed'])
    assert (standing.ranking_points, standing.avg_score) == (stats['rp'], 77.6)
    assert standing.extras == {'Avg Tips': 2.8, 'Avg Auto': 28}
    rating = ratings[number]
    assert (rating.total, rating.auto, rating.teleop) == (43.07, 16.49, 26.58)
    assert list(ratings) == [number]                    # the others carry no breakdown here

    other = next(n for n in standings if n != number)   # record without averages still stands
    assert standings[other].rank and standings[other].avg_score is None and standings[other].extras == {}


def test_get_team_event_statuses(ftc):
    with ftcscout_fixtures() as calls:
        statuses = ftc.get_team_event_statuses(OTHER_TEAM, SEASON)
    assert calls[0] == '/teams/5663/events/2026'
    assert len(calls) == 5          # the list, then one per event for its details
    # Earliest event first; no rank until the event has been played
    assert [(s.event.key, s.rank) for s in statuses] == [
        ('2026:USMICOQ', 4), ('2026:USMIBCQ', 23), ('2026:USMIHOQ2', 2), ('2026:USMINWCMP', None),
    ]
    assert statuses[0].event.name == 'Coloma Qualifier'


def test_get_team_events(ftc):
    with ftcscout_fixtures():
        events = ftc.get_team_events(OUR_TEAM, SEASON)
        assert ftc.get_team_events(OUR_TEAM, 2019) == []
    assert [e.key for e in events] == [UPCOMING_EVENT]


def test_get_team_event_matches(ftc):
    with ftcscout_fixtures():
        matches = ftc.get_team_event_matches(OTHER_TEAM, PLAYED_EVENT)
    assert len(matches) == 8
    assert all(OTHER_TEAM in m.red + m.blue for m in matches)


def test_failures_return_empty(ftc):
    """A network failure or an unexpected body is an empty result, never an exception."""
    import requests
    from unittest.mock import patch

    with patch('requests.get', side_effect=requests.ConnectionError('down')), \
            patch('requests.post', side_effect=requests.ConnectionError('down')):
        assert ftc.get_event(PLAYED_EVENT) is None
        assert ftc.get_event_teams(PLAYED_EVENT) == []
        assert ftc.get_event_matches(PLAYED_EVENT) == []
        assert ftc.get_event_rankings(PLAYED_EVENT) == {}
        assert ftc.get_team_event_statuses(OUR_TEAM, SEASON) == []


def test_stalled_request_is_retried_once(ftc):
    import requests
    from unittest.mock import patch
    from tests.ftcscout_fixtures import FakeResponse

    answers = [requests.Timeout('stalled'), FakeResponse(load('/events/2026/USMIPEQ'))]
    with patch('requests.get', side_effect=answers) as get:
        assert ftc.get_event(UPCOMING_EVENT).name == 'Pellston Qualifier'
    assert get.call_count == 2

    with patch('requests.get', return_value=FakeResponse(None)) as get:
        assert ftc.get_event('2026:NOPE') is None
    assert get.call_count == 1      # a 404 is an answer, not a stall


def test_requests_pause_after_a_stall(ftc):
    """Once the API has stalled twice in a row, later calls return empty at once
    instead of each waiting out its own timeouts, then resume after the pause."""
    import requests
    from unittest.mock import patch
    from web.providers import ftcscout

    with patch('requests.get', side_effect=requests.Timeout('stalled')) as get, \
            patch('requests.post', side_effect=requests.Timeout('stalled')) as post:
        assert ftc.get_event(UPCOMING_EVENT) is None
        assert get.call_count == 2                  # one retry, then give up
        assert ftc.get_event_matches(UPCOMING_EVENT) == []
        assert ftc.get_event_teams(UPCOMING_EVENT) == []
        assert ftc.get_team_event_statuses(OUR_TEAM, SEASON) == []
        assert (get.call_count, post.call_count) == (2, 0)      # nothing more was sent

    with ftcscout_fixtures():
        assert ftc.get_event(UPCOMING_EVENT) is None            # still paused
        with patch.object(ftcscout.time, 'monotonic',
                          return_value=ftcscout.time.monotonic() + ftcscout.PAUSE_AFTER_STALL + 1):
            assert ftc.get_event(UPCOMING_EVENT).name == 'Pellston Qualifier'


def test_graphql_stall_does_not_stack_timeouts(ftc):
    """Teams come from GraphQL with a REST fallback; if GraphQL stalls, the
    fallback is skipped rather than waiting on a second stall."""
    import requests
    from unittest.mock import patch

    with patch('requests.post', side_effect=requests.Timeout('stalled')) as post, \
            patch('requests.get') as get:
        assert ftc.get_event_teams(UPCOMING_EVENT) == []
    assert (post.call_count, get.call_count) == (1, 0)


def test_sync_says_what_it_did(app, client, biobuzz):
    fproto = Team(league=FTC, number=OUR_TEAM, name='FPROTO', is_home=True)
    user = User(username='scout')
    event = Event(game_id=biobuzz.id, name='Pellston Qualifier', external_key=UPCOMING_EVENT)
    db.session.add_all([fproto, user, event])
    db.session.commit()
    with client.session_transaction() as sess:
        sess.update(user_id=user.id, username='scout', team_id=fproto.id, event_id=event.id)

    with ftcscout_fixtures():
        page = client.post('/admin/sync/teams', follow_redirects=True).data.decode()
        assert 'Synced 37 new teams from FTCScout.' in page
        page = client.post('/admin/sync/matches', follow_redirects=True).data.decode()
        assert 'Nothing to sync: FTCScout has no matches for this event yet' in page


# --- An FTC event imported end to end ---

def test_import_fproto_events_teams_and_matches(ftc, biobuzz):
    with ftcscout_fixtures():
        created, skipped = ImportService.import_team_events(OUR_TEAM, SEASON, biobuzz.id)
        assert (created, skipped) == (['Pellston Qualifier'], [])

        event = Event.query.one()
        assert (event.external_key, event.league) == (UPCOMING_EVENT, FTC)
        assert (event.location, event.date) == ('Pellston, MI', date(2026, 12, 4))

        assert ImportService.import_event_teams(event.id) == 37
        assert ImportService.import_event_matches(event.id) == 0    # schedule not posted yet

        # Importing again changes nothing
        assert ImportService.import_team_events(OUR_TEAM, SEASON, biobuzz.id) == (
            [], ['Pellston Qualifier'])
        assert ImportService.import_event_teams(event.id) == 0

    assert Team.query.filter_by(league=FTC).count() == 37
    assert Team.query.filter_by(league=FTC, number=OUR_TEAM).one().name == 'FPROTO'


def test_import_played_event_matches(ftc, biobuzz):
    with ftcscout_fixtures():
        event = ImportService.import_event(PLAYED_EVENT, biobuzz.id)
        assert ImportService.import_event_teams(event.id) == 20
        assert ImportService.import_event_matches(event.id) == 25   # quals only

    matches = Match.query.filter_by(event_id=event.id).order_by(Match.number).all()
    assert [m.number for m in matches] == list(range(1, 26))
    assert all(len(m.red_teams) == 2 and len(m.blue_teams) == 2 for m in matches)
    assert matches[0].external_key == '2026:USMIHOQ2:1'
    # Every team in the schedule was imported with the event
    numbers = {t.number for t in event.teams}
    assert all(n in numbers for m in matches for n in m.red_teams + m.blue_teams)


def test_priority_and_summary_for_an_ftc_event(ftc, biobuzz):
    raw = load(PLAYED_MATCHES)
    for m in raw:
        if m['id'] > 10:
            m.update(hasBeenPlayed=False, actualStartTime=None)

    with ftcscout_fixtures({PLAYED_MATCHES: raw}):
        event = ImportService.import_event(PLAYED_EVENT, biobuzz.id)
        ImportService.import_event_teams(event.id)
        ImportService.import_event_matches(event.id)

        ours = [m.number for m in Match.query.filter_by(event_id=event.id).order_by(Match.number)
                if OTHER_TEAM in m.red_teams + m.blue_teams]
        upcoming = next(n for n in ours if n > 10)

        next_match = PriorityService.get_next_match(event, OTHER_TEAM)
        assert next_match and next_match['match'].number == upcoming
        assert len(PriorityService.get_completed_match_keys(event)) == 10
        assert PriorityService.get_priority_teams(event, OTHER_TEAM)

        remote = TeamSummaryService.build_remote(FTC, OTHER_TEAM, PLAYED_EVENT)

    assert remote['rank'] == 2
    assert remote['videos'] == []
    assert remote['past_events'] == [
        {'name': 'Coloma Qualifier', 'rank': 4},
        {'name': 'Lakeview Qualifier', 'rank': 23},
        {'name': 'Michigan - FiM Championship NW', 'rank': '?'},
    ]


def test_first_ftc_event_can_be_imported_from_the_ui(app, client, biobuzz):
    """A league with no events yet can still reach the import page, bring in its
    first event, pick it, and sync its teams."""
    fproto = Team(league=FTC, number=OUR_TEAM, name='FPROTO', is_home=True)
    user = User(username='scout')
    db.session.add_all([fproto, user])
    db.session.commit()
    with client.session_transaction() as sess:
        sess.update(user_id=user.id, username='scout', team_id=fproto.id)

    picker = client.get('/events').data.decode()
    assert 'No FTC events yet' in picker and 'href="/admin/sync"' in picker
    assert client.get('/scout/matches').status_code == 302      # still needs an event
    assert b'Import Team Events from FTCScout' in client.get('/admin/sync').data

    with ftcscout_fixtures():
        resp = client.post('/admin/sync/import-team-events', follow_redirects=True,
                           data={'team_number': OUR_TEAM, 'year': SEASON, 'game_id': biobuzz.id})
        assert b'Imported 1 new event(s): Pellston Qualifier' in resp.data

        event = Event.query.one()
        client.get(f'/events?event_id={event.id}')
        client.post('/admin/sync/teams')
        client.post('/admin/sync/matches')

        assert len(event.teams) == 37
        assert client.get('/scout/robots').status_code == 200
        assert client.get('/home').status_code == 200      # reads the schedule: keep it on fixtures
