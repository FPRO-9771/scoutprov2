"""FTCScout (FTC). Everything FTCScout-specific lives here: endpoints, the
`season:CODE` event keys, tournament levels, and the raw JSON field names.

Event keys are `"{season}:{code}"` (e.g. `2026:USMIPEQ`), because FTCScout
event codes are only unique within a season.
"""
import logging
import time
from datetime import datetime

import requests

from web.leagues import FTC
from web.providers.base import (
    FINAL, PLAYOFF, QUAL,
    ExtEvent, ExtMatch, ExtRating, ExtStanding, ExtTeam, ExtTeamEventStatus, MatchDataProvider,
    note_failure,
)

logger = logging.getLogger(__name__)

REST_URL = 'https://api.ftcscout.org/rest/v1'
GRAPHQL_URL = 'https://api.ftcscout.org/graphql'
# The API sometimes stalls for most of a minute. A page must still answer well
# inside the web server's 30-second limit, so: short timeouts, one retry, and
# after a stall no further requests for a while (they return empty at once).
TIMEOUT = (3, 6)            # seconds to connect, seconds to wait for the response
PAUSE_AFTER_STALL = 30      # seconds

# The REST team list for an event has numbers but no names; this gets both in one request.
EVENT_TEAMS_QUERY = """
query ($season: Int!, $code: String!) {
  eventByCode(season: $season, code: $code) { teams { team { number name } } }
}
"""

# A season's own averages worth showing beside a team's record: label -> field of
# the stats' `avg` group. Labelled as FIRST's rankings page labels them.
SEASON_AVERAGES = {
    2026: {'Avg Tips': 'tips', 'Avg Auto': 'autoPoints'},
}

LEVELS = {'Quals': QUAL, 'Finals': FINAL}           # anything else is a playoff
LEVEL_PREFIX = {'Semis': 'SF', 'Finals': 'Final', 'DoubleElim': 'Playoff'}
STATIONS = {'One': 1, 'Two': 2, 'Three': 3}


class FTCScoutAdapter(MatchDataProvider):
    league = FTC
    display_name = 'FTCScout'
    short_name = 'FTCScout'
    event_key_hint = 'e.g. 2026:USMIPEQ'
    supports_videos = False

    def team_url(self, number):
        return f'https://ftcscout.org/teams/{number}'

    def season_for_event(self, event_key):
        parts = self._split(event_key)
        return parts[0] if parts else None

    def get_event(self, event_key):
        path = self._event_path(event_key)
        data = self._get(path) if path else None
        return self._event(data) if data else None

    def get_team_events(self, team_number, season):
        return [status.event for status in self.get_team_event_statuses(team_number, season)]

    def get_event_teams(self, event_key):
        parts = self._split(event_key)
        if not parts:
            return []
        data = self._graphql(EVENT_TEAMS_QUERY, {'season': parts[0], 'code': parts[1]}) or {}
        entries = (data.get('eventByCode') or {}).get('teams') or []
        teams = [
            ExtTeam(number=e['team']['number'], name=e['team'].get('name'))
            for e in entries if e.get('team')
        ]
        # Names are a nicety; the REST list still gives the numbers if GraphQL is down
        return teams or [ExtTeam(number=n) for n in self._participations(event_key)]

    def get_event_matches(self, event_key):
        path = self._event_path(event_key)
        data = self._get(f'{path}/matches') if path else None

        def play_order(m):
            return (m.actual_time or m.scheduled_time or 0, m.level != QUAL, m.set_number, m.number)

        return sorted((self._match(event_key, m) for m in data or []), key=play_order)

    def get_event_rankings(self, event_key):
        return {
            number: stats['rank']
            for number, stats in self._participations(event_key).items()
            if stats.get('rank')
        }

    def get_event_standings(self, event_key):
        labels = SEASON_AVERAGES.get((self._split(event_key) or (None,))[0], {})
        standings = {}
        for number, stats in self._participations(event_key).items():
            if not stats.get('rank'):
                continue
            avg = stats.get('avg') or {}
            standings[number] = ExtStanding(
                rank=stats['rank'], wins=stats.get('wins'), losses=stats.get('losses'),
                ties=stats.get('ties'), played=stats.get('qualMatchesPlayed'),
                ranking_points=stats.get('rp'), avg_score=avg.get('totalPointsNp'),
                extras={label: avg[key] for label, key in labels.items() if avg.get(key) is not None},
            )
        return standings

    def get_event_ratings(self, event_key):
        return {
            number: ExtRating(total=opr.get('totalPointsNp'), auto=opr.get('autoPoints'),
                              teleop=opr.get('dcPoints'))
            for number, stats in self._participations(event_key).items()
            if (opr := stats.get('opr'))
        }

    def get_team_event_statuses(self, team_number, season):
        """One request for the team's events, then one per event for its details."""
        statuses = []
        for entry in self._get(f'/teams/{team_number}/events/{season}') or []:
            event = self.get_event(f"{season}:{entry['eventCode']}")
            if event:
                statuses.append(ExtTeamEventStatus(
                    event=event, rank=(entry.get('stats') or {}).get('rank'),
                ))
        return sorted(statuses, key=lambda s: (s.event.start_date is None, s.event.start_date))

    def get_team_event_matches(self, team_number, event_key):
        return [m for m in self.get_event_matches(event_key) if team_number in m.red + m.blue]

    # --- HTTP ---

    _paused_until = 0.0     # shared by every instance: time.monotonic() when requests resume

    @classmethod
    def _stalled(cls, what, error):
        logger.warning(f'FTCScout is not answering ({what} — {error}); '
                       f'pausing requests for {PAUSE_AFTER_STALL}s')
        cls._paused_until = time.monotonic() + PAUSE_AFTER_STALL

    @classmethod
    def _get(cls, endpoint):
        """REST GET. None on any failure (an unknown event is a 404)."""
        for attempt in (1, 2):
            if time.monotonic() < cls._paused_until:
                break
            try:
                resp = requests.get(REST_URL + endpoint, timeout=TIMEOUT)
                resp.raise_for_status()
                return resp.json()
            except requests.Timeout as e:               # slow: worth pausing for
                if attempt == 2:
                    cls._stalled(endpoint, e)
            except requests.ConnectionError as e:       # refused or dropped: fails fast
                logger.warning(f'FTCScout request failed (attempt {attempt}): {endpoint} — {e}')
            except (requests.RequestException, ValueError) as e:
                logger.warning(f'FTCScout request failed: {endpoint} — {e}')
                if getattr(getattr(e, 'response', None), 'status_code', None) == 404:
                    return None                         # FTCScout has no such thing
                break
        note_failure()
        return None

    @classmethod
    def _graphql(cls, query, variables):
        """GraphQL query. Returns the `data` object, or None on any failure."""
        if time.monotonic() < cls._paused_until:
            note_failure()
            return None
        try:
            resp = requests.post(GRAPHQL_URL, json={'query': query, 'variables': variables},
                                 timeout=TIMEOUT)
            resp.raise_for_status()
            return resp.json().get('data')
        except requests.Timeout as e:
            cls._stalled('GraphQL', e)
        except (requests.RequestException, ValueError) as e:
            logger.warning(f'FTCScout GraphQL request failed — {e}')
        note_failure()
        return None

    def _participations(self, event_key):
        """Team number -> that team's stats at the event ({} before it has played)."""
        path = self._event_path(event_key)
        data = self._get(f'{path}/teams') if path else None
        return {t['teamNumber']: t.get('stats') or {} for t in data or []}

    # --- Keys ---

    @staticmethod
    def _split(event_key):
        """'2026:USMIPEQ' -> (2026, 'USMIPEQ'); None if it isn't one of our keys."""
        season, _, code = (event_key or '').partition(':')
        return (int(season), code) if season.isdigit() and code else None

    @classmethod
    def _event_path(cls, event_key):
        parts = cls._split(event_key)
        return f'/events/{parts[0]}/{parts[1]}' if parts else None

    # --- Raw FTCScout JSON -> canonical shapes ---

    @staticmethod
    def _date(value):
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _timestamp(value):
        """ISO string ('2026-11-21T16:45:00.000Z') -> unix seconds."""
        try:
            return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())
        except (ValueError, AttributeError):
            return None

    @classmethod
    def _event(cls, data):
        return ExtEvent(
            key=f"{data['season']}:{data['code']}",
            name=data.get('name') or data['code'],
            city=data.get('city') or None,
            state_prov=data.get('state') or None,
            start_date=cls._date(data.get('start')),
            end_date=cls._date(data.get('end')),
        )

    @classmethod
    def _match(cls, event_key, m):
        level_raw = m.get('tournamentLevel') or ''
        match_id = m['id']
        # Quals are numbered 1..N. A playoff id packs the series and the game
        # within it: 21001 is series 1, game 1.
        number = match_id if level_raw == 'Quals' else match_id % 1000
        series = m.get('series') or 0

        def numbers(alliance):
            teams = [t for t in m.get('teams') or [] if t.get('alliance') == alliance]
            teams.sort(key=lambda t: STATIONS.get(t.get('station'), 9))
            return [t['teamNumber'] for t in teams]

        return ExtMatch(
            key=f'{event_key}:{match_id}',
            level=LEVELS.get(level_raw, PLAYOFF),
            level_raw=level_raw,
            number=number,
            set_number=series,
            red=numbers('Red'),
            blue=numbers('Blue'),
            completed=bool(m.get('hasBeenPlayed')),
            scheduled_time=cls._timestamp(m.get('scheduledStartTime')),
            actual_time=cls._timestamp(m.get('actualStartTime')),
            label=cls._label(level_raw, number, series),
        )

    @staticmethod
    def _label(level_raw, number, series):
        if level_raw == 'Quals':
            return f'Qual {number}'
        prefix = LEVEL_PREFIX.get(level_raw, level_raw)
        if series and number > 1:
            return f'{prefix} {series}-{number}'
        return f'{prefix} {series or number}'
