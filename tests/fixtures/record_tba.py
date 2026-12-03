"""Re-record the TBA fixtures in tests/fixtures/tba/ from the live API.

    TBA_API_KEY=... python tests/fixtures/record_tba.py

One file per endpoint, named by `fixture_name()`. `score_breakdown` is
removed from matches: the app never reads it and it is most of the payload.
Re-recording changes the data, so regenerate the parity snapshots afterwards
(see tests/test_tba_parity.py).
"""
import json
import os
import sys
from pathlib import Path

import requests

BASE_URL = 'https://www.thebluealliance.com/api/v3'
OUT = Path(__file__).parent / 'tba'

YEAR = 2026
EVENT = '2026mitvc'
TEAMS = ['frc9771', 'frc5193']   # FPRO, plus the team that ranked first at EVENT


def fixture_name(endpoint):
    """'/event/2026mitvc/teams' -> 'event_2026mitvc_teams.json'"""
    return endpoint.strip('/').replace('/', '_') + '.json'


def fetch(endpoint, key):
    resp = requests.get(BASE_URL + endpoint, headers={'X-TBA-Auth-Key': key}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                item.pop('score_breakdown', None)
    (OUT / fixture_name(endpoint)).write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
    print(f'{endpoint}: recorded')
    return data


def main():
    key = os.environ.get('TBA_API_KEY')
    if not key:
        sys.exit('Set TBA_API_KEY')
    OUT.mkdir(exist_ok=True)

    for suffix in ('', '/teams', '/matches', '/rankings'):
        fetch(f'/event/{EVENT}{suffix}', key)
    for team in TEAMS:
        for event in fetch(f'/team/{team}/events/{YEAR}', key):
            fetch(f'/team/{team}/event/{event["key"]}/status', key)
            fetch(f'/team/{team}/event/{event["key"]}/matches', key)


if __name__ == '__main__':
    main()
