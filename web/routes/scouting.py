from urllib.parse import urlencode

from flask import Blueprint, jsonify, render_template, request, redirect, url_for, session

from web.auth import from_outbox, login_required
from web.extensions import db
from web.games import get_definition
from web.games.fields import fields_in, fields_in_tabs, form_values, merge_form, parse_form
from web.models.event import Event
from web.models.match import Match
from web.services.import_service import ImportService
from web.services.luck_service import LuckService
from web.services.outcome_service import OutcomeService
from web.services.priority_service import PriorityService
from web.services.robot_service import RobotService
from web.services.team_service import TeamService
from web.utils.current_team import (
    current_league, get_current_team_number, get_match_or_404, get_team_or_404,
)

scouting_bp = Blueprint('scouting', __name__, url_prefix='/scout')

# The robot form's Purple Alliance button. It is about the team, not its robot
# in this season's game, so it is kept on the team rather than in the report.
PURPLE_ALLIANCE = 'purple_alliance'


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


@scouting_bp.route('/robot-form')
@login_required
def robot_form():
    """The robot form for the current event's game, for no team in particular:
    its address says which (?team=<team number>), as with the match form."""
    event = db.session.get(Event, session['event_id'])
    return render_template('scouting/robot_input.html', sections=get_definition(event.game).ROBOT_SECTIONS)


@scouting_bp.route('/robot/<int:team_number>/report')
@login_required
def robot_report(team_number):
    """What is known about a team's robot so far, as the form would submit it."""
    team = get_team_or_404(team_number)
    event = db.session.get(Event, session['event_id'])
    robot = RobotService.get_robot(team.id, event.game_id)
    fields = fields_in(get_definition(event.game).ROBOT_SECTIONS)
    values = form_values(fields, robot.scouting_data) if robot else []
    if team.purple_alliance:
        values.append((PURPLE_ALLIANCE, 'yes'))
    return jsonify(body=urlencode(values))


@scouting_bp.route('/robot/<int:team_number>')
@login_required
def robot_input(team_number):
    """An address from before the form was a single page."""
    return redirect(url_for('scouting.robot_form', team=get_team_or_404(team_number).number))


@scouting_bp.route('/robot/<int:team_number>', methods=['POST'])
@login_required
def robot_save(team_number):
    team = get_team_or_404(team_number)
    event = db.session.get(Event, session['event_id'])

    changed = set(request.form.getlist('_changed'))
    if PURPLE_ALLIANCE in changed:
        TeamService.set_purple_alliance(team, request.form.get(PURPLE_ALLIANCE) == 'yes')
        if changed == {PURPLE_ALLIANCE}:    # only the tag: that isn't a report on the robot
            return _saved(url_for('scouting.robot_list'))

    fields = fields_in(get_definition(event.game).ROBOT_SECTIONS)
    robot = RobotService.get_robot(team.id, event.game_id)
    data = merge_form(fields, request.form, robot.scouting_data if robot else None)
    RobotService.save_robot(team.id, event.game_id, data)
    return _saved(url_for('scouting.robot_list'))


@scouting_bp.route('/robot/<int:team_number>/purple-alliance', methods=['POST'])
@login_required
def purple_alliance_save(team_number):
    """The Purple Alliance button, which saves as it is tapped rather than with the form."""
    team = get_team_or_404(team_number)
    TeamService.set_purple_alliance(team, request.form.get(PURPLE_ALLIANCE) == 'yes')
    return _saved(url_for('scouting.robot_list'))


# --- Match Scouting ---

@scouting_bp.route('/matches')
@login_required
def match_list():
    """Every match with its teams, so picking a match and a robot needs no
    further request (static/js/match-picker.js): the phone keeps this page and
    the match form, and can scout any match with no signal."""
    event = db.session.get(Event, session['event_id'])
    team_number = get_current_team_number()
    ImportService.sync_schedule(event)

    matches = Match.query.filter_by(event_id=event.id).order_by(Match.number).all()
    numbers = sorted({n for m in matches for n in (m.red_teams or []) + (m.blue_teams or [])})
    teams = TeamService.get_by_numbers(current_league(), numbers)
    team_names = {t.number: t.name or '' for t in teams}
    completed_keys = PriorityService.get_completed_match_keys(event)

    return render_template('scouting/match_list.html',
                           matches=matches, team_names=team_names,
                           purple_teams=[t.number for t in teams if t.purple_alliance],
                           lucky_teams=sorted(LuckService.lucky_bots(event)),
                           played={m.id for m in matches if m.external_key in completed_keys},
                           scout_counts=OutcomeService.get_event_scout_counts(event.id),
                           priority_teams=PriorityService.get_priority_teams(event, team_number),
                           next_scouting_match=PriorityService.get_next_scouting_match(event, team_number),
                           schedule=PriorityService.schedule_freshness(event))


@scouting_bp.route('/match-form')
@login_required
def match_form():
    """The match form for the current event's game, for no robot in particular:
    its address says which (?match=<id>&number=<match number>&team=<team number>)
    and static/js/scout-fields.js fills in the rest. One page covers every robot
    in every match, so the phone only has to have loaded it once."""
    event = db.session.get(Event, session['event_id'])
    return render_template('scouting/match_input.html', tabs=get_definition(event.game).MATCH_TABS)


@scouting_bp.route('/match/<int:match_id>/team/<int:team_number>/report')
@login_required
def match_report(match_id, team_number):
    """This scout's earlier report on a robot, as the form would submit it
    (empty if there is none). The form asks for it after it has opened."""
    match = get_match_or_404(match_id)
    team = get_team_or_404(team_number)
    outcome = OutcomeService.get_outcome(match_id, team.id, session['user_id'])
    fields = fields_in_tabs(get_definition(match.event.game).MATCH_TABS)
    return jsonify(body=urlencode(form_values(fields, outcome.scouting_data)) if outcome else '')


# Addresses from before the picker and form were single pages
@scouting_bp.route('/match/<int:match_id>')
@login_required
def match_teams(match_id):
    return redirect(_picker_url(get_match_or_404(match_id)))


@scouting_bp.route('/match/<int:match_id>/team/<int:team_number>')
@login_required
def match_input(match_id, team_number):
    match = get_match_or_404(match_id)
    team = get_team_or_404(team_number)
    return redirect(url_for('scouting.match_form', match=match.id, number=match.number, team=team.number))


@scouting_bp.route('/match/<int:match_id>/team/<int:team_number>', methods=['POST'])
@login_required
def match_save(match_id, team_number):
    match = get_match_or_404(match_id)
    team = get_team_or_404(team_number)

    tabs = get_definition(match.event.game).MATCH_TABS
    scouting_data = parse_form(fields_in_tabs(tabs), request.form)
    OutcomeService.save_outcome(match_id, team.id, session['user_id'], scouting_data)
    return _saved(_picker_url(match))


def _picker_url(match):
    """The match list, opened at one match's teams."""
    return url_for('scouting.match_list', _anchor=f'm{match.id}')


def _saved(next_url):
    """A report sent from the phone's outbox just needs to hear it arrived."""
    return jsonify(ok=True) if from_outbox() else redirect(next_url)
