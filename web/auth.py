from functools import wraps

from flask import session, redirect, url_for

from web.extensions import db
from web.models.event import Event
from web.utils.current_team import current_league, current_team


def team_required(f):
    """Requires a user and a home team, but no event — for the pages that
    create or import events, which a league needs before it has any."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id') or not current_team():
            return redirect(url_for('main.login'))
        return f(*args, **kwargs)
    return decorated


def login_required(f):
    """Requires a user, a home team and an event in that team's league."""
    @wraps(f)
    @team_required
    def decorated(*args, **kwargs):
        event = db.session.get(Event, session['event_id']) if session.get('event_id') else None
        if not event or event.league != current_league():
            session.pop('event_id', None)
            session.pop('event_name', None)
            return redirect(url_for('main.select_event'))
        return f(*args, **kwargs)
    return decorated
