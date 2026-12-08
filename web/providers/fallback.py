"""FallbackProvider: asks one source, and a backup when the first has nothing.

"Nothing" covers both an empty answer and a failed request, so the backup also
fills in when the first source simply hasn't got an event's schedule yet.
"""
from web.providers.base import note_failure, watch_failures

READS = {
    'get_event', 'get_team_events', 'get_event_teams', 'get_event_matches',
    'get_event_rankings', 'get_team_event_statuses', 'get_team_event_matches',
    'get_event_standings', 'get_event_ratings',
}


class FallbackProvider:
    """Looks like `first` (its name, links and settings); reads fall back to `backup`."""

    def __init__(self, first, backup):
        self._first = first
        self._backup = backup

    def __getattr__(self, name):
        attr = getattr(self._first, name)
        if name not in READS:
            return attr

        def read(*args):
            with watch_failures() as failures:
                value = attr(*args)
                if not value:
                    value = getattr(self._backup, name)(*args)
            # Only a failure that left us with nothing is worth reporting
            if failures and not value:
                note_failure()
            return value

        return read
