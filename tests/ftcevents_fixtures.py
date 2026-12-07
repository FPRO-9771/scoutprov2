"""Serve the recorded FTC Events payloads in tests/fixtures/ftcevents/ in place of HTTP.

Patches `requests.get` itself, so it works whatever code makes the call.
"""
import copy
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import requests

from tests.fixtures.record_ftcevents import fixture_name
from web.providers.ftcevents import API_URL

FIXTURES = Path(__file__).parent / 'fixtures' / 'ftcevents'

SEASON = 2026
PLAYED_EVENT = '2026:USMIPEQ'       # finished: quals, playoffs and rankings
UPCOMING_EVENT = '2026:USMINWCMP'   # has a team list, no schedule yet
OUR_TEAM = 39391
CREDENTIALS = ('scout', 'token')    # what tests configure; every request must carry it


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
def ftcevents_fixtures(overrides=None, down=False):
    """Answer FTC Events requests from fixtures. `overrides` maps fixture name ->
    payload; `down` makes every request fail to connect.

    Yields the list of fixture names requested, in order.
    """
    overrides = overrides or {}
    calls = []

    def fake_get(url, params=None, auth=None, **kwargs):
        assert url.startswith(API_URL), f'unexpected request: {url}'
        assert auth == CREDENTIALS, 'request sent without the configured sign-in'
        name = fixture_name(url[len(API_URL):], params or {})
        calls.append(name)
        if down:
            raise requests.ConnectionError('FTC Events is down')
        if name in overrides:
            return FakeResponse(overrides[name])
        path = FIXTURES / name
        return FakeResponse(json.loads(path.read_text()) if path.exists() else None)

    with patch('requests.get', side_effect=fake_get):
        yield calls
