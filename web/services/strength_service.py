from datetime import date

from web.providers import get_provider
from web.utils.parallel import in_parallel


class StrengthService:
    """How teams have done this season, event by event, per the league's data
    provider: rank, record and averages, and a rating of each team's own share of
    its alliances' scores where the provider has one.

    One place for it, whoever asks: pages and the Claude connector alike.
    """

    @staticmethod
    def field(event, ratings=True):
        """`season()` for every team at an event."""
        return StrengthService.season(
            event.league, [t.number for t in event.teams], event.external_key, ratings)

    @staticmethod
    def season(league, team_numbers, event_key, ratings=True):
        """{team number: [row, ...]}: the team's events this season, oldest first.

        A row is {'event': ExtEvent, 'here': whether it is the event asked about,
        'teams': how many were ranked there, 'standing': ExtStanding or None (not
        played yet), 'rating': ExtRating or None}.

        An event is read once however many of the teams were there, so a whole
        field costs a request per team and one or two per event.
        """
        provider = get_provider(league) if event_key else None
        season = provider.season_for_event(event_key) if provider else None
        if not season:
            return {number: [] for number in team_numbers}

        attended = in_parallel(lambda number: provider.get_team_events(number, season), team_numbers)
        keys = sorted({e.key for events in attended for e in events})
        standings = dict(zip(keys, in_parallel(provider.get_event_standings, keys)))
        played = [key for key in keys if standings[key]]
        rated = dict(zip(played, in_parallel(provider.get_event_ratings, played))) if ratings else {}

        return {
            number: [{
                'event': e, 'here': e.key == event_key, 'teams': len(standings[e.key]),
                'standing': standings[e.key].get(number),
                'rating': rated.get(e.key, {}).get(number),
            } for e in sorted(events, key=lambda e: e.start_date or date.max)]
            for number, events in zip(team_numbers, attended)
        }
