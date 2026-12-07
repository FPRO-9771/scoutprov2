from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func

from web.extensions import db
from web.models.outcome import Outcome
from web.models.match import Match

EASTERN = ZoneInfo('America/New_York')


class OutcomeService:

    @staticmethod
    def save_outcome(match_id, team_id, user_id, scouting_data):
        outcome = Outcome.query.filter_by(
            match_id=match_id, team_id=team_id, user_id=user_id
        ).first()
        if outcome:
            outcome.scouting_data = scouting_data
        else:
            outcome = Outcome(
                match_id=match_id,
                team_id=team_id,
                user_id=user_id,
                scouting_data=scouting_data,
            )
            db.session.add(outcome)
        db.session.commit()
        return outcome

    @staticmethod
    def get_outcome(match_id, team_id, user_id):
        return Outcome.query.filter_by(
            match_id=match_id, team_id=team_id, user_id=user_id
        ).first()

    @staticmethod
    def get_event_scout_counts(event_id):
        """How many scouts have reported on each robot in each match of an event:
        {match_id: {team_number: count}}, in one query."""
        from web.models.team import Team
        rows = (
            db.session.query(Outcome.match_id, Team.number, func.count(Outcome.id))
            .join(Match, Match.id == Outcome.match_id)
            .join(Team, Team.id == Outcome.team_id)
            .filter(Match.event_id == event_id)
            .group_by(Outcome.match_id, Team.number)
            .all()
        )
        counts = {}
        for match_id, team_number, count in rows:
            counts.setdefault(match_id, {})[team_number] = count
        return counts

    @staticmethod
    def get_event_scout_leaderboard(event_id):
        from web.models.user import User
        now_eastern = datetime.now(EASTERN)
        start_eastern = now_eastern.replace(hour=0, minute=0, second=0, microsecond=0)
        end_eastern = start_eastern + timedelta(days=1)
        start_utc = start_eastern.astimezone(timezone.utc).replace(tzinfo=None)
        end_utc = end_eastern.astimezone(timezone.utc).replace(tzinfo=None)
        rows = (
            db.session.query(User.username, func.count(Outcome.id))
            .join(Outcome, Outcome.user_id == User.id)
            .join(Match, Match.id == Outcome.match_id)
            .filter(Match.event_id == event_id)
            .filter(Outcome.created_at >= start_utc)
            .filter(Outcome.created_at < end_utc)
            .group_by(User.id, User.username)
            .order_by(func.count(Outcome.id).desc(), User.username)
            .all()
        )
        return [{'username': username, 'count': count} for username, count in rows]
