from web.extensions import db
from web.models.team import Team


class TeamService:
    """Team lookups. Team numbers are only unique within a league, so every
    lookup by number takes the league."""

    @staticmethod
    def get_home_teams():
        return Team.query.filter_by(is_home=True).order_by(Team.league, Team.number).all()

    @staticmethod
    def get_home_team(team_id):
        team = db.session.get(Team, team_id) if team_id else None
        return team if team and team.is_home else None

    @staticmethod
    def set_purple_alliance(team, tagged):
        team.purple_alliance = bool(tagged)
        db.session.commit()

    @staticmethod
    def get_by_number(league, number):
        return Team.query.filter_by(league=league, number=number).first()

    @staticmethod
    def get_by_numbers(league, numbers):
        """Teams for the given numbers, in the same order. Unknown numbers are skipped."""
        if not numbers:
            return []
        teams = Team.query.filter(Team.league == league, Team.number.in_(numbers)).all()
        by_number = {t.number: t for t in teams}
        return [by_number[n] for n in numbers if n in by_number]
