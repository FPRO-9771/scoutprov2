from functools import wraps

from flask import session, redirect, url_for

from web.extensions import db
from web.models.event import Event
from web.utils.current_team import current_league, current_team


def login_required(f):
    """Requires a user, a home team and an event in that team's league."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id') or not current_team():
            return redirect(url_for('main.login'))
        event = db.session.get(Event, session['event_id']) if session.get('event_id') else None
        if not event or event.league != current_league():
            session.pop('event_id', None)
            session.pop('event_name', None)
            return redirect(url_for('main.select_event'))
        return f(*args, **kwargs)
    return decorated
