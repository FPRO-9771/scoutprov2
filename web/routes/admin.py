import json
from datetime import datetime

from flask import Blueprint, abort, render_template, request, redirect, url_for, session, flash

from web.auth import login_required, team_required
from web.extensions import db
from web.games import defined_game_names, has_definition
from web.models.game import Game
from web.models.event import Event
from web.models.match import Match
from web.leagues import get_league
from web.providers import get_provider
from web.services.admin_service import AdminService
from web.services.import_service import ImportService
from web.utils.current_team import (
    current_league, get_current_team_number, get_event_or_404, get_match_or_404,
)

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


@admin_bp.route('/')
@team_required
def index():
    return render_template('admin/index.html')


# --- Games ---

@admin_bp.route('/games')
@team_required
def games():
    return render_template('admin/games.html', games=_league_games(),
                           has_definition=has_definition, defined_names=defined_game_names())


@admin_bp.route('/games/create', methods=['POST'])
@team_required
def create_game():
    name = request.form.get('name', '').strip()
    logo = request.form.get('logo', '').strip() or None
    if not name:
        flash('Game name is required.', 'error')
        return redirect(url_for('admin.games'))
    AdminService.create_game(name, current_league(), logo=logo)
    return redirect(url_for('admin.games'))


@admin_bp.route('/games/<int:game_id>/update', methods=['POST'])
@team_required
def update_game(game_id):
    _get_game_or_404(game_id)
    name = request.form.get('name', '').strip()
    logo = request.form.get('logo', '').strip() or None
    score_config_raw = request.form.get('score_config', '[]').strip()
    try:
        score_config = json.loads(score_config_raw)
    except json.JSONDecodeError:
        flash('Invalid JSON for score config.', 'error')
        return redirect(url_for('admin.games'))
    scoring_guide = request.form.get('scoring_guide')
    AdminService.update_game(game_id, name=name, logo=logo, score_config=score_config,
                             scoring_guide=scoring_guide)
    return redirect(url_for('admin.games'))


# --- Events ---

@admin_bp.route('/events')
@team_required
def events():
    league_events = (
        Event.query.join(Game)
        .filter(Game.league == current_league())
        .order_by(Event.date.desc())
        .all()
    )
    return render_template('admin/events.html', events=league_events, games=_league_games())


@admin_bp.route('/events/create', methods=['POST'])
@team_required
def create_event():
    name = request.form.get('name', '').strip()
    game_id = request.form.get('game_id', type=int)
    location = request.form.get('location', '').strip() or None
    date_str = request.form.get('date', '').strip()
    external_key = request.form.get('external_key', '').strip() or None

    if not name or not game_id:
        flash('Name and game are required.', 'error')
        return redirect(url_for('admin.events'))
    _get_game_or_404(game_id)

    date = None
    if date_str:
        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            pass

    AdminService.create_event(name, game_id, location=location, date=date, external_key=external_key)
    return redirect(url_for('admin.events'))


@admin_bp.route('/events/<int:event_id>/update', methods=['POST'])
@team_required
def update_event(event_id):
    get_event_or_404(event_id)
    name = request.form.get('name', '').strip() or None
    location = request.form.get('location', '').strip() or None
    date_str = request.form.get('date', '').strip()
    external_key = request.form.get('external_key', '').strip() or None

    date = None
    if date_str:
        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            pass

    AdminService.update_event(event_id, name=name, location=location, date=date, external_key=external_key)
    return redirect(url_for('admin.events'))


# --- Teams ---

@admin_bp.route('/teams')
@login_required
def teams():
    event = db.session.get(Event, session.get('event_id'))
    team_list = sorted(event.teams, key=lambda t: t.number) if event else []
    return render_template('admin/teams.html', event=event, teams=team_list)


@admin_bp.route('/teams/add', methods=['POST'])
@login_required
def add_team():
    number = request.form.get('number', type=int)
    name = request.form.get('name', '').strip() or None
    if not number:
        flash('Team number is required.', 'error')
        return redirect(url_for('admin.teams'))

    AdminService.add_team(current_league(), number, name=name)
    event_id = session.get('event_id')
    if event_id:
        AdminService.link_team_to_event(number, event_id)
    return redirect(url_for('admin.teams'))


@admin_bp.route('/teams/unlink', methods=['POST'])
@login_required
def unlink_team():
    team_number = request.form.get('team_number', type=int)
    event_id = session.get('event_id')
    if team_number and event_id:
        AdminService.unlink_team_from_event(team_number, event_id)
    return redirect(url_for('admin.teams'))


# --- Matches ---

@admin_bp.route('/matches')
@login_required
def matches():
    event = db.session.get(Event, session.get('event_id'))
    match_list = Match.query.filter_by(event_id=event.id).order_by(Match.number).all() if event else []
    return render_template('admin/matches.html', event=event, matches=match_list)


@admin_bp.route('/matches/create', methods=['POST'])
@login_required
def create_match():
    event_id = session.get('event_id')
    number = request.form.get('number', type=int)
    red_teams, blue_teams = _alliances_from_form()

    if not event_id or not number:
        flash('Event and match number are required.', 'error')
        return redirect(url_for('admin.matches'))

    AdminService.create_match(event_id, number, red_teams, blue_teams)
    return redirect(url_for('admin.matches'))


@admin_bp.route('/matches/<int:match_id>/edit', methods=['POST'])
@login_required
def edit_match(match_id):
    get_match_or_404(match_id)
    red_teams, blue_teams = _alliances_from_form()

    AdminService.update_match(match_id, red_teams=red_teams, blue_teams=blue_teams)
    return redirect(url_for('admin.matches'))


# --- Data Sync (import from the league's data provider) ---

@admin_bp.route('/sync')
@team_required
def sync():
    event = db.session.get(Event, session['event_id']) if session.get('event_id') else None
    if event and event.league != current_league():
        event = None
    return render_template(
        'admin/sync.html',
        event=event,
        games=_league_games(),
        current_year=datetime.now().year,
    )


@admin_bp.route('/sync/import-team-events', methods=['POST'])
@team_required
def import_team_events():
    year = request.form.get('year', type=int)
    game_id = request.form.get('game_id', type=int)
    team_number = request.form.get('team_number', type=int) or get_current_team_number()

    if not _provider_available():
        return redirect(url_for('admin.sync'))
    if not year or not game_id:
        flash('Year and game are required.', 'error')
        return redirect(url_for('admin.sync'))
    _get_game_or_404(game_id)

    created, skipped = ImportService.import_team_events(team_number, year, game_id)

    if created:
        flash(f'Imported {len(created)} new event(s): {", ".join(created)}', 'success')
    if skipped:
        flash(f'Skipped {len(skipped)} existing event(s): {", ".join(skipped)}', 'info')
    if not created and not skipped:
        flash(f'No events found for team {team_number} in {year}.', 'warning')

    return redirect(url_for('admin.sync'))


@admin_bp.route('/sync/teams', methods=['POST'])
@login_required
def sync_teams():
    if not _provider_available():
        return redirect(url_for('admin.sync'))
    event_id = session.get('event_id')
    if not event_id:
        flash('No event selected.', 'error')
        return redirect(url_for('admin.sync'))

    count = ImportService.import_event_teams(event_id)
    _flash_sync_result(count, 'new team')
    return redirect(url_for('admin.sync'))


@admin_bp.route('/sync/matches', methods=['POST'])
@login_required
def sync_matches():
    if not _provider_available():
        return redirect(url_for('admin.sync'))
    event_id = session.get('event_id')
    if not event_id:
        flash('No event selected.', 'error')
        return redirect(url_for('admin.sync'))

    count = ImportService.import_event_matches(event_id)
    _flash_sync_result(count, 'match', plural='matches')
    return redirect(url_for('admin.sync'))


# --- Helpers ---

def _league_games():
    return Game.query.filter_by(league=current_league()).order_by(Game.name).all()


def _get_game_or_404(game_id):
    game = db.session.get(Game, game_id)
    if not game or game.league != current_league():
        abort(404)
    return game


def _alliances_from_form():
    """red1..N / blue1..N from the match form, N = the league's alliance size."""
    size = get_league(current_league()).alliance_size
    alliances = []
    for color in ('red', 'blue'):
        numbers = [request.form.get(f'{color}{i}', type=int) for i in range(1, size + 1)]
        alliances.append([n for n in numbers if n])
    return alliances


def _flash_sync_result(count, noun, plural=None):
    """A sync that brings in nothing looks the same whether the source had
    nothing new or couldn't be reached, so say which it might be."""
    name = get_provider(current_league()).display_name
    if count:
        flash(f'Synced {count} {noun if count == 1 else plural or noun + "s"} from {name}.', 'success')
    else:
        flash(f'Nothing to sync: {name} has no {plural or noun + "s"} for this event yet, '
              "or it isn't answering right now. Try again in a minute.", 'info')


def _provider_available():
    """Whether the current league has a data provider to import from; flashes if not."""
    if get_provider(current_league()).available:
        return True
    flash(f'No data source is set up for {get_league(current_league()).name} yet — '
          'add teams and matches by hand for now.', 'warning')
    return False
