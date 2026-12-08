from urllib.parse import urlencode

from flask import Blueprint, render_template, request, redirect, url_for, session, flash, make_response

from web.assets import offline_assets, offline_version

from web.auth import login_required
from web.extensions import db
from web.models.event import Event
from web.models.game import Game
from web.routes.oauth import public_url
from web.services.import_service import ImportService
from web.services.outcome_service import OutcomeService
from web.services.priority_service import PriorityService
from web.services.team_service import TeamService
from web.services.user_service import UserService
from web.utils.current_team import current_league, current_team, get_current_team_number

COOKIE_MAX_AGE = 60 * 60 * 24 * 365

# Claude's "Add custom connector" box with the name and address filled in, and where ChatGPT
# adds one (it takes nothing in the link, so that page has the address to copy)
CLAUDE_ADD_CONNECTOR_URL = 'https://claude.ai/customize/connectors'
CHATGPT_PLUGINS_URL = 'https://chatgpt.com/plugins'
CONNECTOR_NAME = 'ScoutPro'

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    return redirect(url_for('main.home'))


@main_bp.route('/home')
@login_required
def home():
    event = db.session.get(Event, session['event_id'])
    ImportService.sync_schedule(event)
    leaderboard = OutcomeService.get_event_scout_leaderboard(session['event_id'])
    team_number = get_current_team_number()
    next_match = PriorityService.get_next_match(event, team_number)
    next_scouting_match = PriorityService.get_next_scouting_match(event, team_number)
    return render_template('home.html', leaderboard=leaderboard, game=event.game,
                           next_match=next_match, next_scouting_match=next_scouting_match,
                           schedule=PriorityService.schedule_freshness(event))


@main_bp.route('/offline')
def offline():
    """What the service worker shows when a page can't be reached and the phone
    has no saved copy of it."""
    return render_template('offline.html')


@main_bp.route('/sw.js')
def service_worker():
    """The service worker (templates/sw.js). Served from the top level so it can
    look after every page, and never cached so phones pick up a new one."""
    response = make_response(render_template('sw.js', assets=offline_assets(), version=offline_version()))
    response.headers['Content-Type'] = 'text/javascript; charset=utf-8'
    response.headers['Cache-Control'] = 'no-cache'
    return response


@main_bp.route('/styleguide')
def styleguide():
    """Every shared piece of UI on one page, for whoever is building the next one."""
    return render_template('styleguide.html')


@main_bp.route('/connect')
def connect():
    """How to add ScoutPro to Claude or ChatGPT (docs/mcp.md). Open to anyone, so the
    link can be sent to a parent who has never signed in here."""
    mcp_url = public_url('/mcp')
    user = UserService.get(session['user_id']) if session.get('user_id') else None
    return render_template(
        'connect.html', mcp_url=mcp_url, name=CONNECTOR_NAME, user=user,
        claude_url=CLAUDE_ADD_CONNECTOR_URL + '?' + urlencode({
            'modal': 'add-custom-connector', 'connectorName': CONNECTOR_NAME, 'connectorUrl': mcp_url}),
        chatgpt_url=CHATGPT_PLUGINS_URL)


@main_bp.route('/scoring-guide')
@login_required
def scoring_guide():
    from web.models.event import Event
    event = db.session.get(Event, session['event_id'])
    if not event:
        return redirect(url_for('main.select_event'))
    return render_template('scoring_guide.html', game=event.game)


@main_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login is two steps: pick a home team (FPRO / FPROTO), then pick or create a name."""
    # Step 1 — home team
    picked = TeamService.get_home_team(request.args.get('team', type=int))
    if picked:
        _set_team(picked)
    team = current_team()
    if not team:
        team = _default_home_team()
        if not team:
            return render_template('login.html', teams=TeamService.get_home_teams())
        _set_team(team)

    # Already signed in (e.g. just switched team) — go pick an event
    if session.get('user_id') and UserService.get(session['user_id']):
        return _to_events()

    # Step 2 — name. POST creates a new user.
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        if not username:
            flash('Please enter a name.', 'error')
            return redirect(url_for('main.login'))

        user = UserService.create(username)
        if not user:
            flash('That name is already taken.', 'error')
            return redirect(url_for('main.login'))

        return _set_user_session(user)

    # GET with select_user param — select existing user
    select_user_id = request.args.get('select_user', type=int)
    if select_user_id:
        user = UserService.get(select_user_id)
        if user:
            return _set_user_session(user)

    # GET — check for remembered user cookie
    remembered_id = request.cookies.get('scout_user_id', type=int)
    if remembered_id:
        user = UserService.get(remembered_id)
        if user:
            return _set_user_session(user)

    return render_template('login.html', team=team, users=UserService.get_all())


@main_bp.route('/switch-team')
def switch_team():
    """Back to the team picker, keeping the signed-in user."""
    session.pop('team_id', None)
    _clear_event()
    response = make_response(redirect(url_for('main.login')))
    response.delete_cookie('scout_team_id')
    return response


@main_bp.route('/logout')
def logout():
    session.clear()
    response = make_response(redirect(url_for('main.login')))
    response.delete_cookie('scout_user_id')
    return response


@main_bp.route('/events')
def select_event():
    if not session.get('user_id') or not current_team():
        return redirect(url_for('main.login'))

    league = current_league()
    event_id = request.args.get('event_id', type=int)
    if event_id:
        event = db.session.get(Event, event_id)
        if event and event.league == league:
            session['event_id'] = event.id
            session['event_name'] = event.name
            return redirect(url_for('main.home'))

    events = (
        Event.query.join(Game)
        .filter(Game.league == league)
        .order_by(Event.date.desc())
        .all()
    )
    return render_template('events.html', events=events)


def _default_home_team():
    """Remembered team from the cookie, or the only home team if there is just one."""
    remembered = TeamService.get_home_team(request.cookies.get('scout_team_id', type=int))
    if remembered:
        return remembered
    home_teams = TeamService.get_home_teams()
    return home_teams[0] if len(home_teams) == 1 else None


def _set_team(team):
    session.permanent = True
    if session.get('team_id') != team.id:
        _clear_event()
    session['team_id'] = team.id


def _clear_event():
    session.pop('event_id', None)
    session.pop('event_name', None)


def _to_events():
    response = make_response(redirect(url_for('main.select_event')))
    response.set_cookie('scout_team_id', str(session['team_id']), max_age=COOKIE_MAX_AGE)
    return response


def _set_user_session(user):
    session.permanent = True
    session['user_id'] = user.id
    session['username'] = user.username
    response = _to_events()
    response.set_cookie('scout_user_id', str(user.id), max_age=COOKIE_MAX_AGE)
    return response
