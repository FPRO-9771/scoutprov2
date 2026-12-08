"""The Blue Alliance (FRC). Everything TBA-specific lives here: endpoints,
auth, `frcNNNN` team keys, comp levels, and the raw JSON field names."""
import logging
import re
from datetime import datetime

import requests
from flask import current_app

from web.leagues import FRC
from web.providers.base import (
    FINAL, PLAYOFF, QUAL,
    ExtEvent, ExtMatch, ExtStanding, ExtTeam, ExtTeamEventStatus, ExtVideo, MatchDataProvider,
    note_failure,
)

logger = logging.getLogger(__name__)

TIMEOUT = (3, 6)    # seconds to connect, seconds to wait for the response

LEVELS = {'qm': QUAL, 'ef': PLAYOFF, 'qf': PLAYOFF, 'sf': PLAYOFF, 'f': FINAL}
LEVEL_ORDER = {'qm': 0, 'ef': 1, 'qf': 2, 'sf': 3, 'f': 4}
LEVEL_PREFIX = {'ef': 'EF', 'qf': 'QF', 'sf': 'SF', 'f': 'F'}

# TBA names each ranking column itself; these two are the same every season
RANKING_COLUMNS = {'Ranking Score': 'ranking_points', 'Avg Match': 'avg_score'}


class TBAAdapter(MatchDataProvider):
    BASE_URL = 'https://www.thebluealliance.com/api/v3'

    league = FRC
    display_name = 'The Blue Alliance'
    short_name = 'TBA'
    event_key_hint = 'e.g. 2026mitvc'
    supports_videos = True

    @property
    def configured(self):
        return bool(current_app.config.get('TBA_API_KEY'))

    def team_url(self, number):
        return f'https://www.thebluealliance.com/team/{number}'

    def season_for_event(self, event_key):
        try:
            return int(event_key[:4])
        except (ValueError, TypeError):
            return None

    def get_event(self, event_key):
        data = self._request(f'/event/{event_key}')
        return self._event(data, default_key=event_key) if data else None

    def get_team_events(self, team_number, season):
        data = self._request(f'/team/{self._team_key(team_number)}/events/{season}') or []
        return [self._event(e) for e in data if e.get('key')]

    def get_event_teams(self, event_key):
        data = self._request(f'/event/{event_key}/teams') or []
        return [
            ExtTeam(number=t['team_number'], name=t.get('nickname'))
            for t in data if t.get('team_number')
        ]

    def get_event_matches(self, event_key):
        return self._matches(self._request(f'/event/{event_key}/matches'))

    def get_event_rankings(self, event_key):
        data = self._request(f'/event/{event_key}/rankings') or {}
        return {
            self._team_number(r['team_key']): r['rank']
            for r in data.get('rankings') or []
        }

    def get_event_standings(self, event_key):
        data = self._request(f'/event/{event_key}/rankings') or {}
        names = [column.get('name') for column in data.get('sort_order_info') or []]
        standings = {}
        for r in data.get('rankings') or []:
            record = r.get('record') or {}
            averages = dict(zip(names, r.get('sort_orders') or []))
            core = {field: averages.pop(name, None) for name, field in RANKING_COLUMNS.items()}
            standings[self._team_number(r['team_key'])] = ExtStanding(
                rank=r['rank'], wins=record.get('wins'), losses=record.get('losses'),
                ties=record.get('ties'), played=r.get('matches_played'), **core,
                extras={k: v for k, v in averages.items() if k and v is not None},
            )
        return standings

    def get_team_event_statuses(self, team_number, season):
        team_key = self._team_key(team_number)
        statuses = []
        for event in self.get_team_events(team_number, season):
            status = self._request(f'/team/{team_key}/event/{event.key}/status') or {}
            ranking = (status.get('qual') or {}).get('ranking') or {}
            statuses.append(ExtTeamEventStatus(event=event, rank=ranking.get('rank')))
        return statuses

    def get_team_event_matches(self, team_number, event_key):
        return self._matches(
            self._request(f'/team/{self._team_key(team_number)}/event/{event_key}/matches')
        )

    # --- HTTP ---

    def _request(self, endpoint):
        """Shared GET with auth header and error handling. None on any failure."""
        api_key = current_app.config.get('TBA_API_KEY')
        if not api_key:
            logger.warning('TBA_API_KEY not set — skipping TBA request')
            return None

        url = f'{self.BASE_URL}{endpoint}'
        try:
            resp = requests.get(url, headers={'X-TBA-Auth-Key': api_key}, timeout=TIMEOUT)
            if resp.status_code == 304:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            logger.warning(f'TBA request failed: {endpoint} — {e}')
            if getattr(e.response, 'status_code', None) != 404:     # 404: TBA has no such thing
                note_failure()
            return None

    # --- Raw TBA JSON -> canonical shapes ---

    @staticmethod
    def _team_key(number):
        return f'frc{number}'

    @staticmethod
    def _team_number(team_key):
        """'frc9771' -> 9771 (also 'frc9771B', an offseason second robot)."""
        return int(re.sub(r'\D', '', team_key))

    @staticmethod
    def _date(value):
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    @classmethod
    def _event(cls, data, default_key=None):
        key = data.get('key') or default_key
        return ExtEvent(
            key=key,
            name=data.get('name') or key,
            short_name=data.get('short_name') or None,
            city=data.get('city') or None,
            state_prov=data.get('state_prov') or None,
            start_date=cls._date(data.get('start_date')),
            end_date=cls._date(data.get('end_date')),
        )

    @classmethod
    def _matches(cls, data):
        """Canonical matches in play order."""
        def play_order(m):
            return (
                m.get('actual_time') or m.get('time') or 0,
                LEVEL_ORDER.get((m.get('comp_level') or '').lower(), 0),
                m.get('match_number') or 0,
            )
        return [cls._match(m) for m in sorted(data or [], key=play_order)]

    @classmethod
    def _match(cls, m):
        level_raw = (m.get('comp_level') or '').lower()
        alliances = m.get('alliances') or {}

        def numbers(color):
            return [cls._team_number(k) for k in (alliances.get(color) or {}).get('team_keys') or []]

        return ExtMatch(
            key=m.get('key'),
            level=LEVELS.get(level_raw, PLAYOFF),
            level_raw=level_raw,
            number=m.get('match_number'),
            set_number=m.get('set_number'),
            red=numbers('red'),
            blue=numbers('blue'),
            completed=bool(m.get('actual_time') or m.get('winning_alliance')),
            scheduled_time=m.get('predicted_time') or m.get('time'),
            actual_time=m.get('actual_time'),
            videos=[
                ExtVideo(url=f'https://www.youtube.com/watch?v={v["key"]}')
                for v in m.get('videos') or []
                if v.get('type') == 'youtube' and v.get('key')
            ],
            label=cls._label(level_raw, m.get('match_number') or 0, m.get('set_number') or 0),
        )

    @staticmethod
    def _label(level_raw, number, set_number):
        if level_raw == 'qm':
            return f'Qual {number}'
        prefix = LEVEL_PREFIX.get(level_raw, level_raw.upper())
        if set_number and number > 1:
            return f'{prefix} {set_number}-{number}'
        return f'{prefix} {set_number or number}'
