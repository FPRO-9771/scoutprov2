import logging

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

        count = 0
        for ext in _provider(event.league).get_event_matches(event.external_key):
            # Only import qualification matches for now
            if ext.level != QUAL:
                continue

            match = Match.query.filter_by(event_id=event.id, number=ext.number).first()
            if not match:
                match = Match(event_id=event.id, number=ext.number)
                db.session.add(match)

            match.red_teams = ext.red
            match.blue_teams = ext.blue
            match.external_key = ext.key
            count += 1

        db.session.commit()
        logger.info(f'Imported {count} matches for {event.name}')
        return count


def _provider(league):
    """Imports read straight from the source so a re-sync sees the latest data."""
    return get_provider(league, cached=False)


def _location(ext):
    return ', '.join(p for p in [ext.city, ext.state_prov] if p) or None
