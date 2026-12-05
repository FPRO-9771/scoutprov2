"""Serve the recorded TBA payloads in tests/fixtures/tba/ in place of HTTP.

Patches `requests.get` itself, so it works whatever code makes the call.
"""
import copy
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import requests

FIXTURES = Path(__file__).parent / 'fixtures' / 'tba'
API_ROOT = 'https://www.thebluealliance.com/api/v3'

EVENT_KEY = '2026mitvc'
YEAR = 2026
OUR_TEAM = 9771
OTHER_TEAM = 5193


def load(endpoint):
    """Recorded payload for an endpoint like '/event/2026mitvc/teams', or None."""
    path = FIXTURES / (endpoint.strip('/').replace('/', '_') + '.json')
    return json.loads(path.read_text()) if path.exists() else None


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status_code = 404 if payload is None else 200

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code} (no fixture)', response=self)

    def json(self):
        return copy.deepcopy(self.payload)


@contextmanager
def tba_fixtures(overrides=None):
    """Answer TBA requests from fixtures. `overrides` maps endpoint -> payload.

    Yields the list of endpoints requested, in order.
    """
    overrides = overrides or {}
    calls = []

    def fake_get(url, **kwargs):
        assert url.startswith(API_ROOT), f'unexpected request: {url}'
        endpoint = url[len(API_ROOT):]
        calls.append(endpoint)
        return FakeResponse(overrides[endpoint] if endpoint in overrides else load(endpoint))

    with patch('requests.get', side_effect=fake_get):
        yield calls


def mid_event_matches(played_through=40):
    """The event's matches as they looked part-way through: quals after
    `played_through` and all playoffs not yet played."""
    matches = load(f'/event/{EVENT_KEY}/matches')
    for m in matches:
        if m['comp_level'] != 'qm' or m['match_number'] > played_through:
            m['actual_time'] = None
            m['post_result_time'] = None
            m['winning_alliance'] = ''
    return matches
