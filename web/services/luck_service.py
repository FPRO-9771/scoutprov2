from flask import g

from web.games import get_definition, has_definition
from web.providers import get_provider
from web.services.game_stats_service import GameStatsService

MIN_MATCHES = 2         # scouted matches before a robot is judged
MIN_ROBOTS = 6          # judged robots before their places mean anything
TOP_OF_RANKINGS = 0.5   # a lucky bot is ranked in this share of the event...
GAP = 0.2               # ...and our scouts put it at least this much of the field further down


class LuckService:
    """Lucky bots: teams ranked well above anything our scouts have seen from
    their robot, so the rank probably owes more to their partners than to them.

    A robot is placed among the scouted robots at each of the game's STRENGTHS,
    and judged by its best place: one that is good at anything isn't lucky.
    """

    @staticmethod
    def lucky_bots(event):
        """{team number: {'rank', 'ranked', 'place', 'judged', 'at', 'why'}} for an
        event's lucky bots: ranked `rank` of `ranked` teams, yet at best `place` of
        the `judged` robots, which is at the metric labelled `at`. Once per request."""
        cache = g.setdefault('lucky_bots', {})
        if event.id not in cache:
            cache[event.id] = LuckService._find(event)
        return cache[event.id]

    @staticmethod
    def _find(event):
        if not event.external_key or not has_definition(event.game):
            return {}
        definition = get_definition(event.game)
        stats = GameStatsService.event_stats(event, definition)
        judged = {team.id: stats['teams'][team.id] for team in event.teams
                  if stats['teams'][team.id]['count'] >= MIN_MATCHES}
        if len(judged) < MIN_ROBOTS:
            return {}
        ranks = LuckService._ranks(event)
        if len(ranks) < MIN_ROBOTS:
            return {}

        places = {key: LuckService._places(judged, key) for key in definition.STRENGTHS}
        lucky = {}
        for team in event.teams:
            rank = ranks.get(team.number)
            if not rank or team.id not in judged:
                continue
            # Its best place, named after a metric it showed something at where there is a choice
            place, _blank, key = min((places[key][team.id], not judged[team.id]['values'][key], key)
                                     for key in definition.STRENGTHS)
            ranked_at = (rank - 1) / (len(ranks) - 1)
            placed_at = (place - 1) / (len(judged) - 1)
            if ranked_at < TOP_OF_RANKINGS and placed_at - ranked_at >= GAP:
                at = stats['metrics'][key]['label']
                lucky[team.number] = {
                    'rank': rank, 'ranked': len(ranks), 'place': place, 'judged': len(judged), 'at': at,
                    'why': f'Ranked {rank} of {len(ranks)}, but at best {place} of the '
                           f'{len(judged)} robots we have scouted ({at})',
                }
        return lucky

    @staticmethod
    def _ranks(event):
        """{team number: rank} from the provider's cache, which only waits for the
        data source the first time an event's rankings are read after a restart."""
        return get_provider(event.league).get_event_rankings(event.external_key)

    @staticmethod
    def _places(judged, key):
        """{team id: place at one metric among the judged robots, 1 = best}. Robots
        level with each other share the worse place (being one of a dozen at the
        same mark isn't standing out); one that showed nothing is last."""
        values = {team_id: stats['values'][key] or 0 for team_id, stats in judged.items()}
        return {team_id: sum(other >= value for other in values.values()) if value else len(values)
                for team_id, value in values.items()}
