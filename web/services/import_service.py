import logging
import threading

from sqlalchemy.exc import SQLAlchemyError

from web.extensions import db
from web.models.event import Event
from web.models.game import Game
from web.models.match import Match
from web.models.team import Team
from web.providers import get_provider
from web.providers.base import QUAL
from web.services.team_service import TeamService

logger = logging.getLogger(__name__)


class ImportService:
    """Copies events, teams and match schedules from the league's data provider."""

    @staticmethod
    def import_event(event_key, game_id):
        """Create or update an Event from provider data. Returns the Event."""
        game = db.session.get(Game, game_id)
        ext = _provider(game.league).get_event(event_key) if game else None
        if not ext:
            logger.warning(f'No external data for event {event_key}')
            return None

        event = Event.query.filter_by(external_key=event_key).first()
        if not event:
            event = Event(external_key=event_key, game_id=game_id)
            db.session.add(event)

        event.name = ext.name
        event.location = _location(ext)
        if ext.start_date:
            event.date = ext.start_date

        db.session.commit()
        logger.info(f'Imported event: {event.name}')
        return event

    @staticmethod
    def import_team_events(team_number, year, game_id):
        """Create Event rows for all events a team is attending in a year.

        Skips any event whose external key is already in the DB so existing
        events are never overwritten. Returns (created, skipped) lists of names.
        """
        game = db.session.get(Game, game_id)
        if not game:
            return [], []

        created, skipped = [], []
        for ext in _provider(game.league).get_team_events(team_number, year):
            if Event.query.filter_by(external_key=ext.key).first():
                skipped.append(ext.name)
                continue

            db.session.add(Event(
                external_key=ext.key,
                game_id=game_id,
                name=ext.name,
                location=_location(ext),
                date=ext.start_date,
            ))
            created.append(ext.name)

        db.session.commit()
        logger.info(f'Imported {len(created)} new events for team {team_number} {year} '
                    f'(skipped {len(skipped)})')
        return created, skipped

    @staticmethod
    def import_event_teams(event_id):
        """Fetch an event's teams from the provider, upsert into DB, link to event."""
        event = db.session.get(Event, event_id)
        if not event or not event.external_key:
            return 0

        count = 0
        for ext in _provider(event.league).get_event_teams(event.external_key):
            team = TeamService.get_by_number(event.league, ext.number)
            if not team:
                team = Team(league=event.league, number=ext.number, name=ext.name or '')
                db.session.add(team)

            if team not in event.teams:
                event.teams.append(team)
                count += 1

        db.session.commit()
        logger.info(f'Imported {count} teams for {event.name}')
        return count

    @staticmethod
    def import_event_matches(event_id):
        """Fetch an event's qualification matches from the provider, upsert into DB."""
        event = db.session.get(Event, event_id)
        if not event or not event.external_key:
            return 0

        quals = _quals(_provider(event.league).get_event_matches(event.external_key))
        _save_matches(event, quals)
        logger.info(f'Imported {len(quals)} matches for {event.name}')
        return len(quals)

    @staticmethod
    def sync_schedule(event):
        """Bring the event's matches in line with the provider's schedule as the
        cache has it, so a schedule posted (or changed) mid-event arrives without
        anyone pressing Sync. Never waits on the provider, and costs nothing
        while the schedule is unchanged. Returns how many matches it wrote."""
        if not event or not event.external_key:
            return 0
        quals = _quals(get_provider(event.league).get_event_matches(event.external_key))
        seen = [(m.number, m.red, m.blue) for m in quals]
        if not quals or _synced.get(event.id) == seen or not _sync_lock.acquire(blocking=False):
            return 0
        try:
            written = _save_matches(event, quals)
            _synced[event.id] = seen
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception(f'Could not sync the schedule for {event.name}')
            return 0
        finally:
            _sync_lock.release()
        if written:
            logger.info(f'Schedule sync: {written} matches added or changed for {event.name}')
        return written


_synced = {}                    # event id -> the schedule last written, to spot a change
_sync_lock = threading.Lock()   # one sync at a time; a page that finds it busy skips its turn


def _quals(ext_matches):
    """Only qualification matches are kept for now."""
    return [m for m in ext_matches if m.level == QUAL]


def _save_matches(event, ext_matches):
    """Upsert provider matches by match number. Returns how many were added or changed."""
    existing = {m.number: m for m in Match.query.filter_by(event_id=event.id)}
    written = 0
    for ext in ext_matches:
        match = existing.get(ext.number)
        if not match:
            match = Match(event_id=event.id, number=ext.number)
            db.session.add(match)
        elif (match.red_teams, match.blue_teams, match.external_key) == (ext.red, ext.blue, ext.key):
            continue
        match.red_teams = ext.red
        match.blue_teams = ext.blue
        match.external_key = ext.key
        written += 1
    if written:
        db.session.commit()
    return written


def _provider(league):
    """Imports read straight from the source so a re-sync sees the latest data."""
    return get_provider(league, cached=False)


def _location(ext):
    return ', '.join(p for p in [ext.city, ext.state_prov] if p) or None
