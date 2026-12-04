"""Re-record the FTCScout fixtures in tests/fixtures/ftcscout/ from the live API.

    python tests/fixtures/record_ftcscout.py

No API key needed. One file per REST endpoint, named by `fixture_name()`, plus
one per GraphQL event-teams query. Match `scores` and the per-team stat
breakdowns are removed: the app never reads them and they are most of the payload.
"""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from web.providers.ftcscout import EVENT_TEAMS_QUERY, GRAPHQL_URL, REST_URL  # noqa: E402

OUT = Path(__file__).parent / 'ftcscout'

SEASON = 2026
PLAYED_EVENT = 'USMIHOQ2'    # finished: quals + playoffs, rankings
UPCOMING_EVENT = 'USMIPEQ'   # FPROTO's first event, recorded before its schedule was posted
TEAMS = [39391, 5663]        # FPROTO, plus a team with several events and ranks

STAT_BREAKDOWNS = ('tot', 'avg', 'opr', 'min', 'max', 'dev')


def fixture_name(endpoint):
    """'/events/2026/USMIPEQ/teams' -> 'events_2026_USMIPEQ_teams.json'"""
    return endpoint.strip('/').replace('/', '_') + '.json'


def graphql_fixture_name(season, code):
    return f'graphql_event_teams_{season}_{code}.json'


def _trim(item):
    if isinstance(item, dict):
        item.pop('scores', None)
        for key in STAT_BREAKDOWNS:
            (item.get('stats') or {}).pop(key, None)


def _save(name, data):
    (OUT / name).write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
    print(f'{name}: recorded')


def fetch(endpoint):
    resp = requests.get(REST_URL + endpoint, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    for item in data if isinstance(data, list) else [data]:
        _trim(item)
    _save(fixture_name(endpoint), data)
    return data


def fetch_event_teams(code):
    resp = requests.post(GRAPHQL_URL, timeout=20, json={
        'query': EVENT_TEAMS_QUERY, 'variables': {'season': SEASON, 'code': code},
    })
    resp.raise_for_status()
    _save(graphql_fixture_name(SEASON, code), resp.json())


def main():
    OUT.mkdir(exist_ok=True)
    recorded = set()

    def event(code, full=False):
        if code not in recorded:
            recorded.add(code)
            fetch(f'/events/{SEASON}/{code}')
        if full:
            fetch(f'/events/{SEASON}/{code}/teams')
            fetch(f'/events/{SEASON}/{code}/matches')
            fetch_event_teams(code)

    event(PLAYED_EVENT, full=True)
    event(UPCOMING_EVENT, full=True)
    for team in TEAMS:
        for entry in fetch(f'/teams/{team}/events/{SEASON}'):
            event(entry['eventCode'])


if __name__ == '__main__':
    main()
