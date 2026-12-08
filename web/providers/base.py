"""Canonical shapes for external match data, and the interface every data
source implements. Outside `web/providers/`, nothing knows which API is in use."""
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date

# --- Telling "the source has nothing" apart from "couldn't reach the source" ---
# Adapters return an empty value either way, so callers never need try/except.
# The cache needs to know the difference: an adapter calls note_failure() when
# a request fails, and whoever cares wraps the call in watch_failures().
_failures = ContextVar('provider_failures', default=None)


def note_failure():
    seen = _failures.get()
    if seen is not None:
        seen.append(True)


@contextmanager
def watch_failures():
    """`with watch_failures() as failures:` — `failures` is non-empty afterwards
    if any provider request inside the block failed."""
    seen = []
    token = _failures.set(seen)
    try:
        yield seen
    finally:
        _failures.reset(token)


QUAL = 'qual'
PLAYOFF = 'playoff'
FINAL = 'final'


@dataclass
class ExtEvent:
    key: str                        # adapter-defined, opaque to the app
    name: str
    short_name: str | None = None
    city: str | None = None
    state_prov: str | None = None
    start_date: date | None = None
    end_date: date | None = None


@dataclass
class ExtTeam:
    number: int
    name: str | None = None         # nickname


@dataclass
class ExtVideo:
    url: str                        # full watch URL
    label: str | None = None


@dataclass
class ExtMatch:
    key: str                        # adapter-defined, unique per event
    level: str                      # QUAL | PLAYOFF | FINAL
    level_raw: str                  # adapter's own level code (e.g. TBA 'qm', 'sf', 'f')
    number: int
    set_number: int | None = None
    red: list[int] = field(default_factory=list)
    blue: list[int] = field(default_factory=list)
    completed: bool = False
    scheduled_time: int | None = None   # unix seconds; best prediction available
    actual_time: int | None = None
    videos: list[ExtVideo] = field(default_factory=list)
    label: str = ''                 # human label, e.g. "Qual 12", "SF 2-1"


@dataclass
class ExtTeamEventStatus:
    event: ExtEvent
    rank: int | None = None


@dataclass
class ExtStanding:
    """One team's qualification record at one event, as the league ranks it."""
    rank: int | None = None
    wins: int | None = None
    losses: int | None = None
    ties: int | None = None
    played: int | None = None
    ranking_points: float | None = None     # average per match
    avg_score: float | None = None          # its alliances' average match score
    extras: dict[str, float] = field(default_factory=dict)  # the game's own averages, by label


@dataclass
class ExtRating:
    """An estimate of how much of its alliances' scores a team accounted for at
    one event (OPR): points per match."""
    total: float | None = None
    auto: float | None = None
    teleop: float | None = None


class MatchDataProvider(ABC):
    """A source of events, teams, matches and rankings for one league.

    Every `get_*` method returns an empty value (None / [] / {}) on failure and
    logs a warning, so callers never need try/except. Match lists come back in
    play order (earliest first).
    """

    league: str
    display_name: str               # "The Blue Alliance"
    short_name: str                 # "TBA" — for buttons
    event_key_hint: str             # example event key, shown on the admin form
    supports_videos: bool
    available = True                # False only for the "no data source" provider

    @property
    def configured(self):
        """Whether the provider has what it needs (e.g. an API key) to make requests."""
        return True

    @abstractmethod
    def team_url(self, number) -> str | None: ...

    @abstractmethod
    def season_for_event(self, event_key) -> int | None: ...

    @abstractmethod
    def get_event(self, event_key) -> ExtEvent | None: ...

    @abstractmethod
    def get_team_events(self, team_number, season) -> list[ExtEvent]: ...

    @abstractmethod
    def get_event_teams(self, event_key) -> list[ExtTeam]: ...

    @abstractmethod
    def get_event_matches(self, event_key) -> list[ExtMatch]: ...

    @abstractmethod
    def get_event_rankings(self, event_key) -> dict[int, int]:
        """Team number -> rank."""

    @abstractmethod
    def get_team_event_statuses(self, team_number, season) -> list[ExtTeamEventStatus]: ...

    @abstractmethod
    def get_team_event_matches(self, team_number, event_key) -> list[ExtMatch]: ...

    def get_event_standings(self, event_key) -> dict[int, ExtStanding]:
        """Team number -> its record at the event. Empty before the event has played,
        and for a source that has no such thing."""
        return {}

    def get_event_ratings(self, event_key) -> dict[int, ExtRating]:
        """Team number -> its rating at the event. Empty for a source without ratings."""
        return {}


class NullProvider(MatchDataProvider):
    """Stands in for a league with no data source: everything comes back empty."""

    display_name = ''
    short_name = ''
    event_key_hint = ''
    supports_videos = False
    available = False

    def __init__(self, league=None):
        self.league = league

    def team_url(self, number):
        return None

    def season_for_event(self, event_key):
        return None

    def get_event(self, event_key):
        return None

    def get_team_events(self, team_number, season):
        return []

    def get_event_teams(self, event_key):
        return []

    def get_event_matches(self, event_key):
        return []

    def get_event_rankings(self, event_key):
        return {}

    def get_team_event_statuses(self, team_number, season):
        return []

    def get_team_event_matches(self, team_number, event_key):
        return []
