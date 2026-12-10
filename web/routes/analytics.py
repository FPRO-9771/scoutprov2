from flask import Blueprint, jsonify, render_template, session

from web.auth import login_required
from web.extensions import db
from web.games import get_definition
from web.models.event import Event
from web.providers import get_provider
from web.services.analytics_service import AnalyticsService
from web.services.game_stats_service import GameStatsService

analytics_bp = Blueprint('analytics', __name__, url_prefix='/analytics')

UNRANKED = 9999  # sorts a team with no rank yet below every ranked one


@analytics_bp.route('/')
@login_required
def dashboard():
    event = db.session.get(Event, session['event_id'])
    definition = get_definition(event.game)

    return render_template('analytics/dashboard.html',
                           unscouted_robots=AnalyticsService.get_unscouted_robots(event),
                           unscouted_matches=AnalyticsService.get_unscouted_matches(event),
                           rows=GameStatsService.dashboard_rows(event, definition),
                           columns=definition.DASHBOARD_COLUMNS, sorted_by=definition.DASHBOARD_SORT,
                           game_id=event.game_id,
                           total_teams=len(event.teams), unranked=UNRANKED)


@analytics_bp.route('/ranks')
@login_required
def ranks():
    """{team number: rank at this event} from the league's data provider, loaded by
    the page after it has rendered (static/js/event-ranks.js)."""
    event = db.session.get(Event, session['event_id'])
    if not event.external_key:
        return jsonify({})
    return jsonify(get_provider(event.league).get_event_rankings(event.external_key))
