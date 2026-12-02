from web import create_app
from web.extensions import db
from web.leagues import FRC, FTC
from web.models.game import Game
from web.models.team import Team

# Teams scouts log in as
HOME_TEAMS = [
    {'league': FRC, 'number': 9771, 'name': 'FPRO', 'tba_key': 'frc9771'},
    {'league': FTC, 'number': 39391, 'name': 'FPROTO', 'tba_key': None},
]

GAMES = [
    {'league': FRC, 'name': 'Rebuilt'},
]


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


def seed_all():
    seed_home_teams()
    seed_games()


if __name__ == '__main__':
    app = create_app()
    with app.app_context():
        seed_all()
