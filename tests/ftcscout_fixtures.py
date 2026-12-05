"""Serve the recorded FTCScout payloads in tests/fixtures/ftcscout/ in place of HTTP.

Patches `requests.get` (REST) and `requests.post` (GraphQL) themselves, so it
works whatever code makes the call.
"""
import copy
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import requests

from web.providers.ftcscout import GRAPHQL_URL, REST_URL

FIXTURES = Path(__file__).parent / 'fixtures' / 'ftcscout'

SEASON = 2026
PLAYED_EVENT = '2026:USMIHOQ2'      # finished: quals, playoffs and rankings
UPCOMING_EVENT = '2026:USMIPEQ'     # FPROTO's first event, before its schedule was posted
OUR_TEAM = 39391
OTHER_TEAM = 5663                   # four events, ranked at three of them

GRAPHQL = 'graphql'                 # what a GraphQL request is recorded as in `calls`


def load(endpoint):
    """Recorded payload for an endpoint like '/events/2026/USMIPEQ/teams', or None."""
    return _read(endpoint.strip('/').replace('/', '_') + '.json')


def _read(name):
    path = FIXTURES / name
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
def ftcscout_fixtures(overrides=None, graphql_down=False):
    """Answer FTCScout requests from fixtures. `overrides` maps REST endpoint -> payload.

    Yields the list of endpoints requested, in order.
    """
    overrides = overrides or {}
    calls = []

    def fake_get(url, **kwargs):
        assert url.startswith(REST_URL), f'unexpected request: {url}'
        endpoint = url[len(REST_URL):]
        calls.append(endpoint)
        return FakeResponse(overrides[endpoint] if endpoint in overrides else load(endpoint))

    def fake_post(url, json=None, **kwargs):
        assert url == GRAPHQL_URL, f'unexpected request: {url}'
        calls.append(GRAPHQL)
        if graphql_down:
            raise requests.ConnectionError('GraphQL is down')
        v = json['variables']
        return FakeResponse(_read(f"graphql_event_teams_{v['season']}_{v['code']}.json"))

    with patch('requests.get', side_effect=fake_get), patch('requests.post', side_effect=fake_post):
        yield calls
