"""CachedProvider: wraps any provider so repeated reads share one request."""
from web.services.cache_service import CacheService

CACHED_METHODS = {
    'get_event', 'get_team_events', 'get_event_teams', 'get_event_matches',
    'get_event_rankings', 'get_team_event_statuses', 'get_team_event_matches',
}

# Seconds; anything not listed uses CacheService.DEFAULT_TTL.
# Event matches drive "what's next", so they go stale fastest.
TTLS = {'get_event_matches': 60}


class CachedProvider:
    """Looks like the wrapped provider; its `get_*` results are cached (empty
    results too, so a struggling API isn't hammered). Treat results as read-only."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name not in CACHED_METHODS:
            return attr

        def cached(*args):
            cache_key = ':'.join(['provider', self._inner.league, name, *map(str, args)])
            value = CacheService.get(cache_key)
            if value is None:
                value = attr(*args)
                CacheService.set(cache_key, value, ttl=TTLS.get(name))
            return value

        return cached
