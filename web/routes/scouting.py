from flask import Blueprint, jsonify, render_template, request, redirect, url_for, session

from web.auth import from_outbox, login_required
from web.extensions import db
from web.games import get_definition
from web.games.fields import fields_in, fields_in_tabs, parse_form
from web.models.event import Event
from web.models.match import Match
from web.services.outcome_service import OutcomeService
from web.services.priority_service import PriorityService
from web.services.robot_service import RobotService
from web.services.team_service import TeamService
from web.utils.current_team import (
    current_league, get_current_team_number, get_match_or_404, get_team_or_404,
)

scouting_bp = Blueprint('scouting', __name__, url_prefix='/scout')


# --- Robot Scouting ---

@scouting_bp.route('/robots')
@login_required
def robot_list():
    event = db.session.get(Event, session['event_id'])
    scouted = RobotService.get_scouted_status(session['event_id'], event.game_id)
    sort = request.args.get('sort', 'number')
    if sort == 'status':
        teams = sorted(event.teams, key=lambda t: (bool(scouted.get(t.id)), t.number))
    else:
        teams = sorted(event.teams, key=lambda t: t.number)
    return render_template('scouting/robot_list.html', teams=teams, scouted=scouted, sort=sort)


@scouting_bp.route('/robot/<int:team_number>')
@login_required
def robot_input(team_number):
    team = get_team_or_404(team_number)
    event = db.session.get(Event, session['event_id'])
    robot = RobotService.get_robot(team.id, event.game_id)
    return render_template('scouting/robot_input.html', team=team,
                           data=robot.scouting_data if robot else {},
                           sections=get_definition(event.game).ROBOT_SECTIONS)


@scouting_bp.route('/robot/<int:team_number>', methods=['POST'])
@login_required
def robot_save(team_number):
    team = get_team_or_404(team_number)
    event = db.session.get(Event, session['event_id'])

    sections = get_definition(event.game).ROBOT_SECTIONS
    RobotService.save_robot(team.id, event.game_id, parse_form(fields_in(sections), request.form))
    return _saved(url_for('scouting.robot_list'))


# --- Match Scouting ---

@scouting_bp.route('/matches')
@login_required
def match_list():
    event_id = session['event_id']
    event = db.session.get(Event, event_id)
    team_number = get_current_team_number()
    show_completed = request.args.get('show_completed') == '1'

    all_matches = Match.query.filter_by(event_id=event_id).order_by(Match.number).all()
    priority_teams = PriorityService.get_priority_teams(event, team_number)
    completed_keys = PriorityService.get_completed_match_keys(event)
    next_scouting_match = PriorityService.get_next_scouting_match(event, team_number)

    if show_completed:
        matches = all_matches
    else:
        matches = [m for m in all_matches if not m.external_key or m.external_key not in completed_keys]

    hidden_count = len(all_matches) - len(matches)

    return render_template('scouting/match_list.html',
                           matches=matches,
                           priority_teams=priority_teams,
                           next_scouting_match=next_scouting_match,
                           schedule=PriorityService.schedule_freshness(event),
                           show_completed=show_completed, hidden_count=hidden_count)


@scouting_bp.route('/match/<int:match_id>')
@login_required
def match_teams(match_id):
    match = get_match_or_404(match_id)

    league = current_league()
    red_teams = TeamService.get_by_numbers(league, match.red_teams or [])
    blue_teams = TeamService.get_by_numbers(league, match.blue_teams or [])

    priority_teams = PriorityService.get_priority_teams(match.event, get_current_team_number())

    scout_counts = OutcomeService.get_match_scout_counts(match_id)
    return render_template('scouting/match_teams.html',
                           match=match, red_teams=red_teams, blue_teams=blue_teams,
                           scout_counts=scout_counts, priority_teams=priority_teams)


@scouting_bp.route('/match/<int:match_id>/team/<int:team_number>')
@login_required
def match_input(match_id, team_number):
    match = get_match_or_404(match_id)
    team = get_team_or_404(team_number)

    outcome = OutcomeService.get_outcome(match_id, team.id, session['user_id'])
    return render_template('scouting/match_input.html', match=match, team=team,
                           data=outcome.scouting_data if outcome else {},
                           tabs=get_definition(match.event.game).MATCH_TABS)


@scouting_bp.route('/match/<int:match_id>/team/<int:team_number>', methods=['POST'])
@login_required
def match_save(match_id, team_number):
    match = get_match_or_404(match_id)
    team = get_team_or_404(team_number)

    tabs = get_definition(match.event.game).MATCH_TABS
    scouting_data = parse_form(fields_in_tabs(tabs), request.form)
    OutcomeService.save_outcome(match_id, team.id, session['user_id'], scouting_data)
    return _saved(url_for('scouting.match_teams', match_id=match_id))


def _saved(next_url):
    """A report sent from the phone's outbox just needs to hear it arrived."""
    return jsonify(ok=True) if from_outbox() else redirect(next_url)
