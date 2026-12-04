from datetime import date

from web.games import get_definition
from web.games.fields import badges
from web.models.robot import Robot
from web.providers import get_provider
from web.services.analytics_service import AnalyticsService
from web.services.game_stats_service import GameStatsService


class TeamSummaryService:
    """Gathers all data needed to render a team summary card."""

    @staticmethod
    def build(team, event):
        summary = TeamSummaryService.build_local(team, event)
        if event:
            summary.update(TeamSummaryService.build_remote(
                event.league, team.number, event.external_key
            ))
        return summary

    @staticmethod
    def build_local(team, event):
        """Fast, DB-only portion of the summary (no external API calls)."""
        summary = {
            'averages': None,
            'robot': None,
            'rank': None,
            'past_events': [],
            'videos': [],
        }
        if not event:
            return summary

        robot = Robot.query.filter_by(team_id=team.id, game_id=event.game_id).first()
        if robot and robot.scouting_data:
            summary['robot'] = robot.scouting_data

        definition = get_definition(event.game)
        if definition:
            summary['stats'] = GameStatsService.team_summary(team, event, definition)
            summary['robot_badges'] = badges(definition.ROBOT_SECTIONS, summary['robot'] or {})
        else:
            summary['averages'] = AnalyticsService.get_team_match_summary(team.id, event.id)

        return summary

    @staticmethod
    def build_remote(league, team_number, event_key):
        """Slow portion from the league's data provider: rank, past events, videos.

        Takes plain values (no ORM objects) so it is safe to call from worker threads.
        """
        result = {'rank': None, 'past_events': [], 'videos': []}
        if not event_key:
            return result

        provider = get_provider(league)
        result['rank'] = provider.get_event_rankings(event_key).get(team_number)

        season = provider.season_for_event(event_key)
        if season:
            result['past_events'] = [
                {'name': s.event.short_name or s.event.name, 'rank': s.rank or '?'}
                for s in provider.get_team_event_statuses(team_number, season)
                if s.event.key != event_key
            ]
            if provider.supports_videos:
                result['videos'] = TeamSummaryService._videos(provider, team_number, season)

        return result

    @staticmethod
    def _videos(provider, team_number, season, per_event=3):
        """Most recent match videos from each of the team's events, newest event first."""
        events = sorted(
            provider.get_team_events(team_number, season),
            key=lambda e: e.start_date or date.min,
            reverse=True,
        )
        videos = []
        for event in events:
            matches = provider.get_team_event_matches(team_number, event.key)
            with_video = [m for m in reversed(matches) if m.videos]
            videos.extend(
                {
                    'label': f'{event.short_name or event.name} — {m.label}',
                    'url': m.videos[0].url,
                }
                for m in with_video[:per_event]
            )
        return videos
