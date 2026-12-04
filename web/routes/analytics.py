from flask import Blueprint, render_template, session

from web.auth import login_required
from web.extensions import db
from web.games import get_definition
from web.models.event import Event
from web.services.analytics_service import AnalyticsService
from web.services.game_stats_service import GameStatsService

analytics_bp = Blueprint('analytics', __name__, url_prefix='/analytics')


@analytics_bp.route('/')
@login_required
def dashboard():
    event = db.session.get(Event, session['event_id'])
    definition = get_definition(event.game)

    return render_template('analytics/dashboard.html',
                           unscouted_robots=AnalyticsService.get_unscouted_robots(event),
                           unscouted_matches=AnalyticsService.get_unscouted_matches(event),
                           rows=GameStatsService.dashboard_rows(event, definition),
                           columns=[heading for _key, heading in definition.DASHBOARD_COLUMNS],
                           total_teams=len(event.teams))
