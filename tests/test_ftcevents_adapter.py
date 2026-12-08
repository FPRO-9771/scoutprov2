"""FTCEventsAdapter: recorded FIRST payloads -> canonical shapes; the fallback
to a second source; and the schedule arriving on its own mid-event."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from web import providers
from web.extensions import db
from web.leagues import FTC
from web.models import Event, Game, Match
from web.providers import get_provider
from web.providers.base import PLAYOFF, QUAL, ExtMatch, note_failure, watch_failures
from web.providers.fallback import FallbackProvider
from web.providers.ftcevents import FTCEventsAdapter
from web.services import import_service
from web.services.cache_service import CacheService
from web.services.import_service import ImportService
from tests.fake_provider import FakeProvider
from tests.ftcevents_fixtures import (
    CREDENTIALS, OUR_TEAM, PLAYED_EVENT, SEASON, UPCOMING_EVENT, ftcevents_fixtures,
)


@pytest.fixture
def first(app):
    app.config['FTC_API_USERNAME'], app.config['FTC_API_TOKEN'] = CREDENTIALS
    CacheService.clear()
    FTCEventsAdapter._zones.clear()
    import_service._synced.clear()
    yield FTCEventsAdapter()
    CacheService.clear()


def test_first_leads_for_ftc_once_it_has_a_token(app):
    assert get_provider(FTC).display_name == 'FTCScout'         # no token: FTCScout alone
    app.config['FTC_API_USERNAME'], app.config['FTC_API_TOKEN'] = CREDENTIALS
    provider = get_provider(FTC)
    assert provider.display_name == 'FIRST' and provider.configured
    assert provider.team_url(OUR_TEAM) == 'https://ftc-events.firstinspires.org/team/39391'


def test_no_token_means_no_request(app):
    with ftcevents_fixtures() as calls, watch_failures() as failures:
        assert FTCEventsAdapter().get_event_matches(PLAYED_EVENT) == []
    assert calls == [] and not failures


def test_event(first):
    with ftcevents_fixtures():
        event = first.get_event(PLAYED_EVENT)
        assert first.get_event('2026:NOSUCH') is None
    assert (event.key, event.name, event.city, event.state_prov) == (
        PLAYED_EVENT, 'Pellston Qualifier', 'Pellston', 'MI')
    assert (event.start_date, event.end_date) == (date(2026, 12, 4), date(2026, 12, 5))


def test_bad_keys_make_no_request(first):
    for bad in ('2026mitvc', 'USMIPEQ', '2026:', '', None):
        assert first.season_for_event(bad) is None
        with ftcevents_fixtures() as calls:
            assert first.get_event(bad) is None
            assert first.get_event_teams(bad) == []
            assert first.get_event_matches(bad) == []
            assert first.get_event_rankings(bad) == {}
        assert calls == []


def test_event_teams_have_names(first):
    with ftcevents_fixtures():
        teams = {t.number: t.name for t in first.get_event_teams(PLAYED_EVENT)}
    assert len(teams) == 37
    assert teams[5292] == 'Red Storm Robotics-White'
    assert OUR_TEAM in teams


def test_matches(first):
    with ftcevents_fixtures():
        matches = first.get_event_matches(PLAYED_EVENT)
    quals = [m for m in matches if m.level == QUAL]
    playoffs = [m for m in matches if m.level == PLAYOFF]
    assert (len(quals), len(playoffs)) == (47, 10)
    assert all(m.completed and len(m.red) == 2 and len(m.blue) == 2 for m in matches)

    q1 = quals[0]
    assert (q1.key, q1.number, q1.label) == ('2026:USMIPEQ:1', 1, 'Qual 1')
    assert (q1.red, q1.blue) == ([23588, 32241], [39016, 17352])     # station order
    # 11:05 at the venue is 16:05 UTC: times come as Eastern clock time
    eastern = ZoneInfo('America/New_York')
    assert q1.scheduled_time == datetime(2026, 12, 5, 11, 5, tzinfo=eastern).timestamp()
    assert q1.actual_time < q1.scheduled_time

    # Playoff keys match FTCScout's ids, so either source recognises the other's matches
    assert [m.key for m in playoffs][:2] == ['2026:USMIPEQ:21001', '2026:USMIPEQ:22001']
    assert playoffs[-1].label == 'Playoff 10'
    assert matches == sorted(matches, key=lambda m: m.actual_time)   # play order


def test_matches_without_a_timezone_carry_no_times(first):
    with ftcevents_fixtures(overrides={'2026_events_eventCode-USMIPEQ.json': {'events': []}}):
        matches = first.get_event_matches(PLAYED_EVENT)
    assert len(matches) == 57
    assert all(m.scheduled_time is None and m.actual_time is None for m in matches)
    assert [m.number for m in matches[:3]] == [1, 2, 3]


def test_event_before_its_schedule(first):
    with ftcevents_fixtures(), watch_failures() as failures:
        assert first.get_event_matches(UPCOMING_EVENT) == []
        assert first.get_event_rankings(UPCOMING_EVENT) == {}
        assert len(first.get_event_teams(UPCOMING_EVENT)) > 0
    assert not failures         # "nothing yet" is an answer, not an outage


def test_rankings_and_team_statuses(first):
    with ftcevents_fixtures():
        rankings = first.get_event_rankings(PLAYED_EVENT)
        statuses = first.get_team_event_statuses(OUR_TEAM, SEASON)
    assert len(rankings) == 37 and rankings[OUR_TEAM] == 6 and rankings[15104] == 1
    assert [(s.event.key, s.rank) for s in statuses] == [(PLAYED_EVENT, 6)]


def test_standings_name_the_averages_first_leaves_unnamed(first):
    with ftcevents_fixtures() as calls:
        standings = first.get_event_standings(PLAYED_EVENT)
        assert first.get_event_standings(UPCOMING_EVENT) == {}
        assert first.get_event_ratings(PLAYED_EVENT) == {}      # FIRST has no ratings...
    assert 'ratings' not in ' '.join(calls)                     # ...and doesn't ask for any
    ours = standings[OUR_TEAM]
    assert len(standings) == 37
    assert (ours.rank, ours.wins, ours.losses, ours.ties, ours.played) == (6, 4, 1, 0, 5)
    assert (ours.ranking_points, ours.avg_score) == (3.4, 77.6)
    assert ours.extras == {'Avg Tips': 2.8, 'Avg Auto': 28.0}


def test_standings_for_a_season_whose_columns_we_have_not_named(first):
    row = {'rank': 1, 'teamNumber': 7, 'wins': 2, 'losses': 0, 'ties': 0, 'matchesPlayed': 2,
           'sortOrder1': 9.0, 'sortOrder2': 8.0}
    with ftcevents_fixtures({'2031_rankings_ANY.json': {'rankings': [row]}}):
        standing = first.get_event_standings('2031:ANY')[7]
    assert (standing.rank, standing.wins, standing.played) == (1, 2, 2)
    assert (standing.ranking_points, standing.avg_score, standing.extras) == (None, None, {})


def test_ratings_come_from_the_backup_when_first_has_none(first):
    backup = FakeProvider()
    backup.ratings[PLAYED_EVENT] = {OUR_TEAM: 'a rating'}
    with ftcevents_fixtures():
        both = FallbackProvider(first, backup)
        assert both.get_event_ratings(PLAYED_EVENT) == {OUR_TEAM: 'a rating'}
        assert both.get_event_standings(PLAYED_EVENT)[OUR_TEAM].rank == 6
    assert backup.calls == ['get_event_ratings']


def test_outage_is_reported_as_a_failure(first):
    with ftcevents_fixtures(down=True), watch_failures() as failures:
        assert first.get_event_matches(PLAYED_EVENT) == []
        assert first.get_event_rankings(PLAYED_EVENT) == {}
    assert failures


# --- Fallback to a second source ---

class Down(FakeProvider):
    def get_event_rankings(self, event_key):
        note_failure()
        return {}


def test_fallback_asks_the_backup_only_when_the_first_has_nothing():
    first, backup = FakeProvider(), FakeProvider()
    first.rankings['e1'] = {1: 1}
    backup.rankings.update(e1={9: 9}, e2={2: 1})
    both = FallbackProvider(first, backup)

    assert both.get_event_rankings('e1') == {1: 1} and backup.calls == []
    assert both.get_event_rankings('e2') == {2: 1}
    assert both.display_name == first.display_name


def test_fallback_hides_a_failure_the_backup_covered():
    backup = FakeProvider()
    backup.rankings['e1'] = {2: 1}
    with watch_failures() as failures:
        assert FallbackProvider(Down(), backup).get_event_rankings('e1') == {2: 1}
    assert not failures
    with watch_failures() as failures:
        assert FallbackProvider(Down(), FakeProvider()).get_event_rankings('e1') == {}
    assert failures


# --- The schedule arrives on its own ---

@pytest.fixture
def ftc_event(app, monkeypatch):
    provider = FakeProvider()
    provider.league = FTC
    monkeypatch.setitem(providers.ADAPTERS, FTC, lambda: provider)
    CacheService.clear()
    import_service._synced.clear()
    game = Game(name='BioBuzz', league=FTC, score_config=[])
    db.session.add(game)
    db.session.commit()
    event = Event(game_id=game.id, name='Pellston', external_key='2026:USMIPEQ')
    db.session.add(event)
    db.session.commit()
    yield event, provider
    CacheService.clear()


def _qual(number, red, blue):
    return ExtMatch(key=f'2026:USMIPEQ:{number}', level=QUAL, level_raw='Quals',
                    number=number, red=red, blue=blue)


def test_schedule_syncs_when_it_appears_and_when_it_changes(ftc_event):
    event, provider = ftc_event
    assert ImportService.sync_schedule(event) == 0          # nothing posted yet
    assert Match.query.count() == 0

    provider.event_matches[event.external_key] = [
        _qual(1, [1, 2], [3, 4]), _qual(2, [5, 6], [7, 8]),
        ExtMatch(key='2026:USMIPEQ:21001', level=PLAYOFF, level_raw='DoubleElim', number=1),
    ]
    CacheService.clear()                                    # as when the cached copy is renewed
    assert ImportService.sync_schedule(event) == 2          # quals only
    assert ImportService.sync_schedule(event) == 0          # unchanged: nothing to do
    assert Match.query.count() == 2

    provider.event_matches[event.external_key][1] = _qual(2, [5, 6], [7, 9])    # a replay swap
    CacheService.clear()
    assert ImportService.sync_schedule(event) == 1
    assert Match.query.filter_by(number=2).one().blue_teams == [7, 9]


def test_schedule_sync_keeps_hand_entered_matches(ftc_event):
    """Matches typed in before the provider had them are matched up by number."""
    event, provider = ftc_event
    db.session.add(Match(event_id=event.id, number=1, red_teams=[1, 2], blue_teams=[3, 4]))
    db.session.commit()
    provider.event_matches[event.external_key] = [_qual(1, [1, 2], [3, 4])]

    assert ImportService.sync_schedule(event) == 1          # gains its key, nothing duplicated
    match = Match.query.one()
    assert match.external_key == '2026:USMIPEQ:1'
