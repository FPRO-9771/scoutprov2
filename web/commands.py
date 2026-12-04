import random

import click
from flask.cli import with_appcontext

from web.extensions import db
from web.models.game import Game
from web.models.user import User
from web.models.event import Event
from web.models.match import Match
from web.models.robot import Robot
from web.models.outcome import Outcome
from web.games import get_definition
from web.games.fields import fields_in, fields_in_tabs
from web.leagues import FRC, get_league
from web.providers import get_provider
from web.services.import_service import ImportService
from web.services.team_service import TeamService


# Two target events for v1
TARGET_EVENTS = [
    '2026mitvc',   # Traverse City, MI
    '2026mibig',   # Ferris State (Big Rapids), MI
]


@click.command('seed')
@with_appcontext
def seed_command():
    """Seed home teams (FPRO, FPROTO), the Rebuilt game, and import target events + teams."""
    from seed_data import seed_all
    seed_all()
    game = Game.query.filter_by(league=FRC, name='Rebuilt').first()

    # Import events
    provider = get_provider(FRC)
    if not provider.configured:
        click.echo(f'{provider.display_name} is not configured — skipping event import. '
                   'Set its API key in .env to import events.')
        return

    for event_key in TARGET_EVENTS:
        event = ImportService.import_event(event_key, game.id)
        if event:
            count = ImportService.import_event_teams(event.id)
            click.echo(f'Imported event {event.name} with {count} teams')
        else:
            click.echo(f'Could not import event {event_key}')


@click.command('import-matches')
@click.argument('event_key')
@with_appcontext
def import_matches_command(event_key):
    """Pull match schedule for an event from its league's data provider."""
    from web.models.event import Event

    event = Event.query.filter_by(external_key=event_key).first()
    if not event:
        click.echo(f'Event {event_key} not found in DB. Run `flask seed` first.')
        return

    count = ImportService.import_event_matches(event.id)
    click.echo(f'Imported {count} matches for {event.name}')


@click.command('seed-demo')
@with_appcontext
def seed_demo_command():
    """Seed demo scouting data for testing analytics and UI."""
    # Ensure base seed exists
    event = Event.query.first()
    if not event:
        click.echo('No events found. Run `flask seed` first.')
        return

    game = event.game
    league = get_league(game.league)

    # Create a test user
    user = User.query.filter_by(username='demo-scout').first()
    if not user:
        user = User(username='demo-scout')
        db.session.add(user)
        db.session.commit()
        click.echo('Created demo user: demo-scout')

    # Create sample matches if none exist
    if Match.query.filter_by(event_id=event.id).count() == 0:
        teams = [t.number for t in event.teams]
        size = league.alliance_size
        if len(teams) < size * 2:
            click.echo(f'Need at least {size * 2} teams. Import more teams first.')
            return
        for i in range(1, 11):
            random.shuffle(teams)
            match = Match(
                event_id=event.id, number=i,
                red_teams=teams[:size], blue_teams=teams[size:size * 2],
            )
            db.session.add(match)
        db.session.commit()
        click.echo('Created 10 demo matches')

    # Seed robot builds
    definition = get_definition(game)
    robot_fields = fields_in(definition.ROBOT_SECTIONS)
    match_fields = fields_in_tabs(definition.MATCH_TABS)
    robot_count = 0
    for team in event.teams:
        existing = Robot.query.filter_by(team_id=team.id, game_id=game.id).first()
        if not existing:
            db.session.add(Robot(team_id=team.id, game_id=game.id,
                                 scouting_data=_random_answers(robot_fields)))
            robot_count += 1
    db.session.commit()
    click.echo(f'Seeded {robot_count} robot builds')

    # Seed match outcomes
    matches = Match.query.filter_by(event_id=event.id).all()
    outcome_count = 0
    for match in matches:
        all_numbers = (match.red_teams or []) + (match.blue_teams or [])
        for num in all_numbers:
            team = TeamService.get_by_number(league.key, num)
            if not team:
                continue
            existing = Outcome.query.filter_by(
                match_id=match.id, team_id=team.id, user_id=user.id
            ).first()
            if not existing:
                outcome = Outcome(
                    match_id=match.id, team_id=team.id, user_id=user.id,
                    scouting_data=_random_answers(match_fields),
                )
                db.session.add(outcome)
                outcome_count += 1
    db.session.commit()
    click.echo(f'Seeded {outcome_count} match outcomes')
    click.echo('Demo data seeding complete!')


def _random_answers(fields):
    """A plausible random answer for every field of a game's form."""
    answers = {}
    for f in fields:
        kind = f['type']
        if kind == 'choice':
            answers[f['key']] = random.choice(f['options'])['value']
        elif kind == 'multi':
            answers[f['key']] = [o['value'] for o in f['options'] if random.random() < 0.3]
        elif kind == 'yesno':
            answers[f['key']] = random.choice([True, False])
        elif kind == 'counter':
            answers[f['key']] = random.randint(f['min'], min(f['max'], 8))
        elif kind in ('rating', 'defense'):
            answers[f['key']] = random.randint(f['min'], f['max'])
        else:
            answers[f['key']] = ''
    return answers
