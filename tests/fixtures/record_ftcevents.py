"""Re-record the FTC Events fixtures in tests/fixtures/ftcevents/ from FIRST's live API.

    FTC_API_USERNAME=... FTC_API_TOKEN=... python tests/fixtures/record_ftcevents.py

One file per request, named by `fixture_name()`. Score fields are removed from
matches, and from rankings everything but the rank, record and named averages:
the app never reads the rest.
"""
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from web.providers.ftcevents import API_URL  # noqa: E402

OUT = Path(__file__).parent / 'ftcevents'

SEASON = 2026
PLAYED_EVENT = 'USMIPEQ'        # finished: quals, playoffs and rankings
UPCOMING_EVENT = 'USMINWCMP'    # recorded with a team list but no schedule yet
TEAM = 39391                    # FPROTO

KEEP_RANKING = ('rank', 'teamNumber', 'wins', 'losses', 'ties', 'matchesPlayed',
                'sortOrder1', 'sortOrder2', 'sortOrder3', 'sortOrder4')


def fixture_name(endpoint, params):
    """('/2026/teams', {'eventCode': 'USMIPEQ', 'page': 1}) -> '2026_teams_eventCode-USMIPEQ_page-1.json'"""
    parts = [endpoint.strip('/').replace('/', '_')]
    parts += [f'{key}-{params[key]}' for key in sorted(params)]
    return '_'.join(parts) + '.json'


def _trim(data):
    for match in data.get('schedule') or []:
        for key in [k for k in match if k.startswith('score') or k in ('redWins', 'blueWins')]:
            del match[key]
    if 'rankings' in data:
        data['rankings'] = [{k: r[k] for k in KEEP_RANKING} for r in data['rankings']]
    return data


def fetch(endpoint, **params):
    auth = (os.environ['FTC_API_USERNAME'], os.environ['FTC_API_TOKEN'])
    resp = requests.get(API_URL + endpoint, params=params, auth=auth, timeout=20)
    resp.raise_for_status()
    name = fixture_name(endpoint, params)
    (OUT / name).write_text(json.dumps(_trim(resp.json()), indent=1, sort_keys=True) + '\n')
    print(f'{name}: recorded')


def main():
    OUT.mkdir(exist_ok=True)
    for code in (PLAYED_EVENT, UPCOMING_EVENT):
        fetch(f'/{SEASON}/events', eventCode=code)
        fetch(f'/{SEASON}/teams', eventCode=code, page=1)
        fetch(f'/{SEASON}/schedule/{code}/qual/hybrid')
        fetch(f'/{SEASON}/schedule/{code}/playoff/hybrid')
        fetch(f'/{SEASON}/rankings/{code}')
    fetch(f'/{SEASON}/events', teamNumber=TEAM)
    fetch(f'/{SEASON}/rankings/{PLAYED_EVENT}', teamNumber=TEAM)


if __name__ == '__main__':
    main()
