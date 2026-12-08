"""FIRST's own FTC Events API (FTC). Everything specific to it lives here:
endpoints, sign-in, its venue-local times, and the raw JSON field names.

This is where FTCScout gets its data, so it is the more direct source. It needs
a username and token (FTC_API_USERNAME / FTC_API_TOKEN), free from
https://ftc-events.firstinspires.org/services/API.

Event keys are `"{season}:{code}"` (e.g. `2026:USMIPEQ`) and match keys are
built the same way as the FTCScout adapter's, so events and matches imported
from either source line up with the other.
"""
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from flask import current_app

from web.leagues import FTC
from web.providers.base import (
    PLAYOFF, QUAL,
    ExtEvent, ExtMatch, ExtStanding, ExtTeam, ExtTeamEventStatus, MatchDataProvider, note_failure,
)

logger = logging.getLogger(__name__)

API_URL = 'https://ftc-api.firstinspires.org/v2.0'
TIMEOUT = (3, 6)            # seconds to connect, seconds to wait for the response
LEVELS = (QUAL, PLAYOFF)    # also the API's own names for its two tournament levels

# The rankings carry a season's averages as sortOrder1, sortOrder2, ... with no names.
# These are the columns of FIRST's own rankings page for that season, in order;
# a season not listed here gives rank and record only.
SORT_ORDERS = {
    2026: ('ranking_points', 'avg_score', 'Avg Tips', 'Avg Auto'),
}


class FTCEventsAdapter(MatchDataProvider):
    league = FTC
    display_name = 'FIRST'
    short_name = 'FIRST'
    event_key_hint = 'e.g. 2026:USMIPEQ'
    supports_videos = False

    @property
    def configured(self):
        return bool(self._credentials())

    def team_url(self, number):
        return f'https://ftc-events.firstinspires.org/team/{number}'

    def season_for_event(self, event_key):
        parts = self._split(event_key)
        return parts[0] if parts else None

    def get_event(self, event_key):
        raw = self._raw_event(event_key)
        return self._event(event_key, raw) if raw else None

    def get_team_events(self, team_number, season):
        data = self._get(f'/{season}/events', teamNumber=team_number) or {}
        events = [self._event(f"{season}:{e['code']}", e) for e in data.get('events') or []]
        return sorted(events, key=lambda e: (e.start_date is None, e.start_date))

    def get_event_teams(self, event_key):
        parts = self._split(event_key)
        if not parts:
            return []
        teams, page, pages = [], 1, 1
        while page <= pages:
            data = self._get(f'/{parts[0]}/teams', eventCode=parts[1], page=page)
            if not data:
                break
            teams += [ExtTeam(number=t['teamNumber'], name=t.get('nameShort'))
                      for t in data.get('teams') or []]
            pages = data.get('pageTotal') or 1
            page += 1
        return teams

    def get_event_matches(self, event_key):
        """Qualification and playoff matches, played or not (the "hybrid" schedule)."""
        parts = self._split(event_key)
        if not parts:
            return []
        matches = []
        for level in LEVELS:
            data = self._get(f'/{parts[0]}/schedule/{parts[1]}/{level}/hybrid') or {}
            matches += data.get('schedule') or []
        if not matches:
            return []
        zone = self._zone(event_key)

        def play_order(m):
            return (m.actual_time or m.scheduled_time or 0, m.level != QUAL, m.set_number, m.number)

        return sorted((self._match(event_key, m, zone) for m in matches), key=play_order)

    def get_event_rankings(self, event_key):
        parts = self._split(event_key)
        data = self._get(f'/{parts[0]}/rankings/{parts[1]}') if parts else None
        return {r['teamNumber']: r['rank'] for r in (data or {}).get('rankings') or [] if r.get('rank')}

    def get_event_standings(self, event_key):
        parts = self._split(event_key)
        data = self._get(f'/{parts[0]}/rankings/{parts[1]}') if parts else None
        names = SORT_ORDERS.get(parts[0], ()) if parts else ()
        standings = {}
        for r in (data or {}).get('rankings') or []:
            if not r.get('rank'):
                continue
            averages = {name: r.get(f'sortOrder{i}') for i, name in enumerate(names, start=1)}
            standings[r['teamNumber']] = ExtStanding(
                rank=r['rank'], wins=r.get('wins'), losses=r.get('losses'), ties=r.get('ties'),
                played=r.get('matchesPlayed'),
                ranking_points=averages.pop('ranking_points', None),
                avg_score=averages.pop('avg_score', None),
                extras={k: v for k, v in averages.items() if v is not None},
            )
        return standings

    def get_team_event_statuses(self, team_number, season):
        """One request for the team's events, then one per event for its rank there."""
        statuses = []
        for event in self.get_team_events(team_number, season):
            code = event.key.partition(':')[2]
            data = self._get(f'/{season}/rankings/{code}', teamNumber=team_number) or {}
            ranks = [r.get('rank') for r in data.get('rankings') or []]
            statuses.append(ExtTeamEventStatus(event=event, rank=ranks[0] if ranks else None))
        return statuses

    def get_team_event_matches(self, team_number, event_key):
        return [m for m in self.get_event_matches(event_key) if team_number in m.red + m.blue]

    # --- HTTP ---

    @staticmethod
    def _credentials():
        """(username, token), or None when they aren't set."""
        config = current_app.config
        pair = (config.get('FTC_API_USERNAME'), config.get('FTC_API_TOKEN'))
        return pair if all(pair) else None

    @classmethod
    def _get(cls, endpoint, **params):
        """GET with sign-in. None on any failure (an unknown event is a 404)."""
        credentials = cls._credentials()
        if not credentials:
            logger.warning('FTC_API_USERNAME / FTC_API_TOKEN not set — skipping FTC Events request')
            return None
        try:
            resp = requests.get(API_URL + endpoint, params=params, auth=credentials, timeout=TIMEOUT)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as e:
            logger.warning(f'FTC Events request failed: {endpoint} — {e}')
            if getattr(getattr(e, 'response', None), 'status_code', None) != 404:
                note_failure()
            return None

    def _raw_event(self, event_key):
        parts = self._split(event_key)
        data = self._get(f'/{parts[0]}/events', eventCode=parts[1]) if parts else None
        events = (data or {}).get('events') or []
        return events[0] if events else None

    # --- Keys and times ---

    @staticmethod
    def _split(event_key):
        """'2026:USMIPEQ' -> (2026, 'USMIPEQ'); None if it isn't one of our keys."""
        season, _, code = (event_key or '').partition(':')
        return (int(season), code) if season.isdigit() and code else None

    _zones = {}     # event key -> ZoneInfo; an event doesn't move, so asked for once

    def _zone(self, event_key):
        """The venue's timezone: match times come as local clock time with no zone.
        None if it can't be found, and then the matches carry no times."""
        if event_key not in self._zones:
            try:
                self._zones[event_key] = ZoneInfo((self._raw_event(event_key) or {})['timezone'])
            except (KeyError, TypeError, ValueError, OSError):
                return None
        return self._zones[event_key]

    @staticmethod
    def _timestamp(value, zone):
        """Venue-local '2026-12-05T11:05:00' -> unix seconds."""
        try:
            return int(datetime.fromisoformat(value).replace(tzinfo=zone).timestamp()) if zone else None
        except (ValueError, TypeError):
            return None

    # --- Raw FTC Events JSON -> canonical shapes ---

    @staticmethod
    def _date(value):
        try:
            return datetime.fromisoformat(value).date()
        except (ValueError, TypeError):
            return None

    @classmethod
    def _event(cls, event_key, data):
        return ExtEvent(
            key=event_key,
            name=data.get('name') or data['code'],
            city=data.get('city') or None,
            state_prov=data.get('stateprov') or None,
            start_date=cls._date(data.get('dateStart')),
            end_date=cls._date(data.get('dateEnd')),
        )

    @classmethod
    def _match(cls, event_key, m, zone):
        qual = m.get('tournamentLevel') == 'QUALIFICATION'
        number = m['matchNumber']
        series = m.get('series') or 0
        # Same ids as FTCScout: quals are 1..N; a playoff packs the series and
        # the game within it (21001 is series 1, game 1).
        match_id = number if qual else 20000 + series * 1000 + number

        def numbers(colour):
            teams = [t for t in m.get('teams') or []
                     if (t.get('station') or '').startswith(colour) and t.get('teamNumber')]
            return [t['teamNumber'] for t in sorted(teams, key=lambda t: t['station'])]

        if qual:
            label = f'Qual {number}'
        else:
            label = f'Playoff {series}-{number}' if number > 1 else f'Playoff {series}'
        return ExtMatch(
            key=f'{event_key}:{match_id}',
            level=QUAL if qual else PLAYOFF,
            level_raw=m.get('tournamentLevel') or '',
            number=number,
            set_number=series,
            red=numbers('Red'),
            blue=numbers('Blue'),
            completed=bool(m.get('postResultTime')),
            scheduled_time=cls._timestamp(m.get('startTime'), zone),
            actual_time=cls._timestamp(m.get('actualStartTime'), zone),
            label=label,
        )
