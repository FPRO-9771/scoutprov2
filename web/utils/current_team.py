"""The home team (and therefore league) the scout picked at login, plus
lookups that 404 when a record belongs to another league."""
from flask import abort, g, session

from web.extensions import db
from web.leagues import get_league
from web.models.event import Event
from web.models.match import Match
from web.providers import get_provider
from web.services.team_service import TeamService


def current_team():
    """Home Team chosen for this session, or None."""
    team_id = session.get('team_id')
    cached = g.get('current_team')
    if cached is None or cached[0] != team_id:
        g.current_team = (team_id, TeamService.get_home_team(team_id))
    return g.current_team[1]


def current_league():
    """League key ('frc' / 'ftc') of the current home team, or None."""
    team = current_team()
    return team.league if team else None


def get_current_team_number():
    team = current_team()
    return team.number if team else None


def get_event_or_404(event_id):
    event = db.session.get(Event, event_id) if event_id else None
    if not event or event.league != current_league():
        abort(404)
    return event


def get_match_or_404(match_id):
    match = db.session.get(Match, match_id)
    if not match or match.event.league != current_league():
        abort(404)
    return match


def get_team_or_404(number):
    team = TeamService.get_by_number(current_league(), number)
    if not team:
        abort(404)
    return team


def template_context():
    """Injected into every template."""
    team = current_team()
    return {
        'current_team': team,
        'current_league': get_league(team.league) if team else None,
        'provider': get_provider(team.league if team else None),
    }
