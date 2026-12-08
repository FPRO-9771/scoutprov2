from concurrent.futures import ThreadPoolExecutor
from datetime import date

from flask import current_app

from web.games import get_definition
from web.games.fields import badges
from web.models.robot import Robot
from web.providers import get_provider
from web.services.game_stats_service import GameStatsService


class TeamSummaryService:
    """Gathers the data for a team summary card, in two halves: `build_local`
    (our database, rendered with the page) and `build_remote` (the league's data
    provider, fetched by the page afterwards so it never holds the page up)."""

    @staticmethod
    def build_local(team, event):
        """Fast, DB-only portion of the summary (no external API calls)."""
        return TeamSummaryService.build_local_many([team], event)[team.id]

    @staticmethod
    def build_local_many(teams, event):
        """{team id: local summary} for several teams, with one robot query for all of them."""
        definition = get_definition(event.game)
        robots = Robot.query.filter(
            Robot.game_id == event.game_id, Robot.team_id.in_([t.id for t in teams]),
        ).all()
        robot_data = {r.team_id: r.scouting_data or None for r in robots}
        return {
            team.id: {
                'stats': GameStatsService.team_summary(team, event, definition),
                'robot': robot_data.get(team.id),
                'said': TeamSummaryService._said(definition, robot_data.get(team.id) or {}),
            }
            for team in teams
        }

    @staticmethod
    def _said(definition, robot_data):
        """What the team told us in the pit interview, filed under the summary bar
        each answer belongs to: [(bar title, [answer, ...])], leftovers under 'Robot'."""
        answers = {b['key']: b['text'] for b in badges(definition.ROBOT_SECTIONS, robot_data)}
        lines = [(title, [answers.pop(key) for key in keys if key in answers])
                 for title, _bar, _details, keys in definition.SUMMARY_BARS]
        lines.append(('Robot', list(answers.values())))
        return [(title, texts) for title, texts in lines if texts]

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
    def standings(league, team_numbers, event_key, history=True):
        """{team number: {'rank': its rank at this event or None}} per the league's
        data provider. With `history`, each also has 'season_events': the team's
        other events this season, oldest first, as {name, date, rank}.

        An event's rankings are read once however many of the teams were there, so
        a whole field costs a request per team and one per event, not one per
        team per event."""
        provider = get_provider(league) if event_key else None
        ranks = provider.get_event_rankings(event_key) if provider else {}
        result = {number: {'rank': ranks.get(number)} for number in team_numbers}
        if not history:
            return result
        season = provider.season_for_event(event_key) if provider else None
        attended = TeamSummaryService.in_parallel(
            lambda number: [e for e in provider.get_team_events(number, season) if e.key != event_key],
            team_numbers if season else [])
        keys = sorted({e.key for events in attended for e in events})
        ranks_at = dict(zip(keys, TeamSummaryService.in_parallel(provider.get_event_rankings, keys)))
        for number, events in zip(team_numbers, attended or [[] for _ in team_numbers]):
            result[number]['season_events'] = [
                {'name': e.name, 'date': e.start_date and e.start_date.isoformat(),
                 'rank': ranks_at[e.key].get(number)}
                for e in sorted(events, key=lambda e: e.start_date or date.max)]
        return result

    @staticmethod
    def in_parallel(fn, items, workers=16):
        """[fn(item) for item in items], run side by side inside the app, so a cold
        cache costs one provider round-trip rather than one per team. `fn` must not
        touch ORM objects."""
        items = list(items)
        if not items:
            return []
        app = current_app._get_current_object()

        def run(item):
            with app.app_context():
                return fn(item)

        with ThreadPoolExecutor(max_workers=min(len(items), workers)) as pool:
            return list(pool.map(run, items))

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
