"""Outside data never holds a page up, and pages say how current it is."""
import pytest

from web.models import Event
from web.providers import cached, get_provider
from web.providers.base import ExtMatch, note_failure
from web.services.cache_service import CacheService
from web.services.priority_service import PriorityService

KEY = '2025mitraverse'      # the seeded event's key


def _match(number, completed=False):
    return ExtMatch(key=f'{KEY}_qm{number}', number=number, level='qual', level_raw='qm',
                    label=f'Q{number}', red=[9771], blue=[1234], completed=completed)


@pytest.fixture
def background(monkeypatch):
    """Background refreshes are collected here instead of run on a thread."""
    tasks = []
    monkeypatch.setattr(cached, 'run_in_background', tasks.append)
    return tasks


def _expire(method, *args):
    CacheService.peek(':'.join(['provider', 'frc', method, *args]))['expires'] = 0


def test_first_read_waits_then_reads_come_from_the_cache(app, fake_provider, background):
    fake_provider.event_matches[KEY] = [_match(1)]
    provider = get_provider('frc')
    assert [m.number for m in provider.get_event_matches(KEY)] == [1]
    provider.get_event_matches(KEY)
    assert fake_provider.calls == ['get_event_matches'] and not background


def test_out_of_date_copy_is_served_while_a_fresh_one_is_fetched(app, fake_provider, background):
    fake_provider.event_matches[KEY] = [_match(1)]
    provider = get_provider('frc')
    provider.get_event_matches(KEY)

    fake_provider.event_matches[KEY] = [_match(1), _match(2)]
    _expire('get_event_matches', KEY)
    assert len(provider.get_event_matches(KEY)) == 1       # answered at once, from the old copy
    assert len(provider.get_event_matches(KEY)) == 1
    assert len(background) == 1                            # and only one refresh was started

    background.pop()()
    assert len(provider.get_event_matches(KEY)) == 2


def test_last_good_copy_survives_when_the_source_cannot_be_reached(app, fake_provider, background):
    fake_provider.event_matches[KEY] = [_match(1)]
    provider = get_provider('frc')
    provider.get_event_matches(KEY)

    def unreachable(event_key):
        note_failure()
        return []
    fake_provider.get_event_matches = unreachable
    _expire('get_event_matches', KEY)
    provider.get_event_matches(KEY)
    background.pop()()

    assert [m.number for m in provider.get_event_matches(KEY)] == [1]
    status = provider.freshness('get_event_matches', KEY)
    assert status['failing'] and status['fetched_at']
    assert not background                                  # backing off, not retrying on every read


def test_source_with_nothing_is_not_a_failure(app, fake_provider, background):
    provider = get_provider('frc')
    assert provider.get_event_matches(KEY) == []
    assert provider.freshness('get_event_matches', KEY)['failing'] is False


def test_source_unreachable_from_the_start(app, fake_provider, background):
    def unreachable(event_key):
        note_failure()
        return []
    fake_provider.get_event_matches = unreachable
    provider = get_provider('frc')
    assert provider.get_event_matches(KEY) == []
    assert provider.freshness('get_event_matches', KEY) == {'fetched_at': None, 'failing': True}


def test_home_says_how_current_the_schedule_is(authed_client, fake_provider):
    fake_provider.event_matches[KEY] = [_match(1)]
    page = authed_client.get('/home').get_data(as_text=True)
    assert 'data-text="Match schedule updated {when}"' in page and 'data-updated-unix="' in page


def test_home_says_when_the_schedule_source_is_unreachable(authed_client, seeded_app, fake_provider, background):
    fake_provider.event_matches[KEY] = [_match(1)]
    authed_client.get('/home')

    def unreachable(event_key):
        note_failure()
        return []
    fake_provider.get_event_matches = unreachable
    _expire('get_event_matches', KEY)
    authed_client.get('/home')
    background.pop()()

    page = authed_client.get('/home').get_data(as_text=True)
    assert "Match schedule last updated {when} — can't reach Fake Data Source right now" in page


def test_event_without_a_provider_key_has_no_freshness(app, seeded_app, fake_provider):
    with seeded_app.app_context():
        event = Event.query.first()
        event.external_key = None
        assert PriorityService.schedule_freshness(event) is None


def test_team_page_does_not_wait_for_the_provider(authed_client, fake_provider):
    fake_provider.rankings[KEY] = {1234: 7}
    page = authed_client.get('/teams/1234').get_data(as_text=True)
    assert fake_provider.calls == []                       # nothing fetched to render the page
    assert 'data-url="/teams/1234/remote"' in page and 'js/remote-summary.js' in page

    data = authed_client.get('/teams/1234/remote').get_json()
    assert list(data.values())[0]['rank'] == 7
