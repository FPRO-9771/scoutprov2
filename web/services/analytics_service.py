from collections import defaultdict

from web.extensions import db
from web.models.match import Match
from web.models.outcome import Outcome
from web.models.robot import Robot
from web.services.team_service import TeamService


class AnalyticsService:
    """What has and hasn't been scouted at an event. Team stats live in GameStatsService."""

    @staticmethod
    def get_team_outcomes(team_id, event_id):
        return (
            Outcome.query
            .join(Match, Outcome.match_id == Match.id)
            .filter(Match.event_id == event_id, Outcome.team_id == team_id)
            .order_by(Match.number)
            .all()
        )

    @staticmethod
    def get_unscouted_robots(event):
        scouted_ids = {
            team_id for (team_id,) in
            db.session.query(Robot.team_id).filter_by(game_id=event.game_id)
        }
        return [t for t in sorted(event.teams, key=lambda t: t.number) if t.id not in scouted_ids]

    @staticmethod
    def get_unscouted_matches(event):
        """Matches with at least one robot nobody has scouted, in match order."""
        matches = Match.query.filter_by(event_id=event.id).order_by(Match.number).all()

        scouted = defaultdict(set)  # match id -> ids of the teams scouted in it
        pairs = (
            db.session.query(Outcome.match_id, Outcome.team_id)
            .join(Match, Outcome.match_id == Match.id)
            .filter(Match.event_id == event.id)
            .distinct()
        )
        for match_id, team_id in pairs:
            scouted[match_id].add(team_id)

        numbers = {n for m in matches for n in (m.red_teams or []) + (m.blue_teams or [])}
        teams = {t.number: t for t in TeamService.get_by_numbers(event.league, sorted(numbers))}

        result = []
        for match in matches:
            in_match = (match.red_teams or []) + (match.blue_teams or [])
            unscouted = [teams[n] for n in in_match
                         if n in teams and teams[n].id not in scouted[match.id]]
            if unscouted:
                result.append({
                    'match': match,
                    'scouted': len(in_match) - len(unscouted),
                    'total': len(in_match),
                    'unscouted_teams': unscouted,
                })
        return result
