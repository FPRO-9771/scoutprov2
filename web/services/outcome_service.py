from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func

from web.extensions import db
from web.services.cache_service import CacheService
from web.models.outcome import Outcome
from web.models.match import Match

EASTERN = ZoneInfo('America/New_York')

# Gold stars on the scouting leaderboard: 5 for first place, 4 for second, down to 1 for fifth
TOP_STARS = 5

# The leaderboard is kept in memory, as every page's header shows the scout's stars. A saved
# report drops it; the time limit covers reports changed any other way, and the day turning over
LEADERBOARD_TTL = 60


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
        CacheService.drop(OutcomeService._leaderboard_key(db.session.get(Match, match_id).event_id))
        return outcome

    @staticmethod
    def _leaderboard_key(event_id):
        return f'scout_leaderboard:{event_id}'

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
        """Today's scouts at an event, most match reports first. Each row has the scout's
        rank (scouts level on reports share one) and the gold stars it earns.
        Answered from memory when it can be: treat the rows as read-only."""
        key = OutcomeService._leaderboard_key(event_id)
        leaderboard = CacheService.get(key)
        if leaderboard is None:
            leaderboard = OutcomeService._count_scout_leaderboard(event_id)
            CacheService.set(key, leaderboard, LEADERBOARD_TTL)
        return leaderboard

    @staticmethod
    def get_scout_stars(event_id, user_id):
        """Gold stars a scout holds on today's leaderboard: 0 below fifth place, or before
        their first match report of the day."""
        rows = OutcomeService.get_event_scout_leaderboard(event_id)
        return next((row['stars'] for row in rows if row['user_id'] == user_id), 0)

    @staticmethod
    def _count_scout_leaderboard(event_id):
        from web.models.user import User
        now_eastern = datetime.now(EASTERN)
        start_eastern = now_eastern.replace(hour=0, minute=0, second=0, microsecond=0)
        end_eastern = start_eastern + timedelta(days=1)
        start_utc = start_eastern.astimezone(timezone.utc).replace(tzinfo=None)
        end_utc = end_eastern.astimezone(timezone.utc).replace(tzinfo=None)
        rows = (
            db.session.query(User.id, User.username, func.count(Outcome.id))
            .join(Outcome, Outcome.user_id == User.id)
            .join(Match, Match.id == Outcome.match_id)
            .filter(Match.event_id == event_id)
            .filter(Outcome.created_at >= start_utc)
            .filter(Outcome.created_at < end_utc)
            .group_by(User.id, User.username)
            .order_by(func.count(Outcome.id).desc(), User.username)
            .all()
        )
        leaderboard = []
        for place, (user_id, username, count) in enumerate(rows, start=1):
            level = leaderboard and leaderboard[-1]['count'] == count
            rank = leaderboard[-1]['rank'] if level else place
            leaderboard.append({'user_id': user_id, 'username': username, 'count': count,
                                'rank': rank, 'stars': max(TOP_STARS + 1 - rank, 0)})
        return leaderboard
