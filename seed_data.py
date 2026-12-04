import re
from pathlib import Path

from web import create_app
from web.extensions import db
from web.leagues import FRC, FTC
from web.models.game import Game
from web.models.team import Team

# Teams scouts log in as
HOME_TEAMS = [
    {'league': FRC, 'number': 9771, 'name': 'FPRO'},
    {'league': FTC, 'number': 39391, 'name': 'FPROTO'},
]

GAMES = [
    {'league': FRC, 'name': 'Rebuilt'},
    {'league': FTC, 'name': 'BioBuzz'},
]

# One markdown file per game, named after the game (e.g. biobuzz.md)
SCORING_GUIDES_DIR = Path(__file__).parent / 'scoring_guides'


def seed_home_teams():
    """Seed the home teams if they don't already exist; mark existing ones as home."""
    for spec in HOME_TEAMS:
        team = Team.query.filter_by(league=spec['league'], number=spec['number']).first()
        if not team:
            db.session.add(Team(**spec, is_home=True))
            print(f"Seeded {spec['league'].upper()} team {spec['number']} {spec['name']}")
        else:
            team.is_home = True
            print(f"{spec['league'].upper()} team {spec['number']} already exists")
    db.session.commit()


def seed_games():
    """Seed games if they don't already exist."""
    for spec in GAMES:
        if not Game.query.filter_by(league=spec['league'], name=spec['name']).first():
            db.session.add(Game(**spec, score_config=[]))
            print(f"Seeded game {spec['name']}")
        else:
            print(f"Game {spec['name']} already exists")
    db.session.commit()


def _slug(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


def seed_scoring_guides():
    """Fill in scoring guides for existing games that don't have one yet."""
    guides = {path.stem: path for path in SCORING_GUIDES_DIR.glob('*.md')}
    for game in Game.query.all():
        path = guides.get(_slug(game.name))
        if path and not game.scoring_guide:
            game.scoring_guide = path.read_text().strip()
            print(f'Seeded scoring guide for {game.name}')
    db.session.commit()


def seed_all():
    seed_home_teams()
    seed_games()
    seed_scoring_guides()


if __name__ == '__main__':
    app = create_app()
    with app.app_context():
        seed_all()
