import logging
from concurrent.futures import ThreadPoolExecutor

from flask import Blueprint, current_app, jsonify, render_template, session

from web.auth import login_required
from web.games import get_definition
from web.models.match import Match
from web.services.game_stats_service import GameStatsService
from web.services.team_service import TeamService
from web.services.team_summary_service import TeamSummaryService
from web.utils.current_team import current_league, get_current_team_number, get_match_or_404

logger = logging.getLogger(__name__)

matches_bp = Blueprint('matches', __name__, url_prefix='/matches')


@matches_bp.route('/prep')
@login_required
def prep_list():
    event_id = session['event_id']
    all_matches = Match.query.filter_by(event_id=event_id).order_by(Match.number).all()
    our_team = get_current_team_number()

    matches = []
    for match in all_matches:
        if our_team in (match.red_teams or []):
            matches.append((match, 'red'))
        elif our_team in (match.blue_teams or []):
            matches.append((match, 'blue'))

    return render_template('matches/prep_list.html', matches=matches)


@matches_bp.route('/prep/<int:match_id>')
@login_required
def prep_detail(match_id):
    match = get_match_or_404(match_id)
    event = match.event
    red_teams = _resolve_teams(match.red_teams or [])
    blue_teams = _resolve_teams(match.blue_teams or [])

    summaries = {
        team.id: TeamSummaryService.build_local(team, event)
        for team in red_teams + blue_teams
    }

    definition = get_definition(event.game) if event else None
    matchup = (GameStatsService.matchup(event, definition, red_teams, blue_teams)
               if definition else None)

    return render_template('matches/prep_detail.html',
                           match=match, red_teams=red_teams, blue_teams=blue_teams,
                           summaries=summaries, matchup=matchup)


@matches_bp.route('/prep/<int:match_id>/remote')
@login_required
def prep_remote(match_id):
    """Lazy-loaded provider data (rank, past events, videos) for every team in the match.

    Fetches all teams in parallel so cold-cache latency is one provider round-trip,
    not N sequential ones.
    """
    match = get_match_or_404(match_id)
    event = match.event
    league, event_key = event.league, event.external_key

    team_numbers = (match.red_teams or []) + (match.blue_teams or [])
    tasks = [(t.id, t.number) for t in _resolve_teams(team_numbers)]

    app = current_app._get_current_object()

    def fetch(task):
        team_id, number = task
        with app.app_context():
            return team_id, TeamSummaryService.build_remote(league, number, event_key)

    results = {}
    if tasks:
        with ThreadPoolExecutor(max_workers=min(len(tasks), 8)) as pool:
            for team_id, data in pool.map(fetch, tasks):
                results[team_id] = data

    return jsonify(results)


@matches_bp.route('/<int:match_id>')
@login_required
def detail(match_id):
    return render_template('stub.html', title=f'Match {match_id}', message='Match detail page.')


def _resolve_teams(team_numbers):
    return TeamService.get_by_numbers(current_league(), team_numbers)
