"""External match data (events, teams, matches, rankings, videos).

    provider = get_provider(event.league)
    provider.get_event_matches(event.external_key)   # -> list[ExtMatch]

Services work with the canonical shapes in `base.py`; each data source's
specifics stay inside its adapter module.
"""
from web.leagues import FRC
from web.providers.base import NullProvider
from web.providers.cached import CachedProvider
from web.providers.tba import TBAAdapter

# The only place a league is tied to a data source
ADAPTERS = {
    FRC: TBAAdapter,
}


def get_provider(league, cached=True):
    """Provider for a league. Leagues without a data source get a NullProvider
    (`available` is False, every read is empty).

    `cached=False` reads straight from the source — for imports, which must see
    the latest schedule.
    """
    adapter = ADAPTERS.get(league)
    if not adapter:
        return NullProvider(league)
    return CachedProvider(adapter()) if cached else adapter()
