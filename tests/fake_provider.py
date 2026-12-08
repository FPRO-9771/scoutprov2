"""In-memory MatchDataProvider for service and route tests."""
from web.leagues import FRC
from web.providers.base import MatchDataProvider


class FakeProvider(MatchDataProvider):
    league = FRC
    display_name = 'Fake Data Source'
    short_name = 'Fake'
    event_key_hint = 'e.g. fake-event'
    supports_videos = True

    def __init__(self):
        self.events = {}            # event_key -> ExtEvent
        self.team_events = {}       # (team_number, season) -> [ExtEvent]
        self.event_teams = {}       # event_key -> [ExtTeam]
        self.event_matches = {}     # event_key -> [ExtMatch]
        self.rankings = {}          # event_key -> {team_number: rank}
        self.statuses = {}          # (team_number, season) -> [ExtTeamEventStatus]
        self.team_matches = {}      # (team_number, event_key) -> [ExtMatch]
        self.standings = {}         # event_key -> {team_number: ExtStanding}
        self.ratings = {}           # event_key -> {team_number: ExtRating}
        self.calls = []             # method names, in call order

    def team_url(self, number):
        return f'https://fake.example/team/{number}'

    def season_for_event(self, event_key):
        return 2026

    def get_event(self, event_key):
        self.calls.append('get_event')
        return self.events.get(event_key)

    def get_team_events(self, team_number, season):
        self.calls.append('get_team_events')
        return self.team_events.get((team_number, season), [])

    def get_event_teams(self, event_key):
        self.calls.append('get_event_teams')
        return self.event_teams.get(event_key, [])

    def get_event_matches(self, event_key):
        self.calls.append('get_event_matches')
        return self.event_matches.get(event_key, [])

    def get_event_rankings(self, event_key):
        self.calls.append('get_event_rankings')
        return self.rankings.get(event_key, {})

    def get_team_event_statuses(self, team_number, season):
        self.calls.append('get_team_event_statuses')
        return self.statuses.get((team_number, season), [])

    def get_team_event_matches(self, team_number, event_key):
        self.calls.append('get_team_event_matches')
        return self.team_matches.get((team_number, event_key), [])

    def get_event_standings(self, event_key):
        self.calls.append('get_event_standings')
        return self.standings.get(event_key, {})

    def get_event_ratings(self, event_key):
        self.calls.append('get_event_ratings')
        return self.ratings.get(event_key, {})
