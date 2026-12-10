"""CachedProvider: wraps any provider so pages don't wait on the data source.

The first read of anything fetches it. After that a read always answers at once
from the last copy; when that copy is out of date, a fresh one is fetched in the
background for the next read. If the source can't be reached, the last good copy
stays (marked `failing`) and the fetch is retried a little later.
"""
import threading
import time

from flask import current_app

from web.providers.base import watch_failures
from web.services.cache_service import CacheService

CACHED_METHODS = {
    'get_event', 'get_team_events', 'get_event_teams', 'get_event_matches',
    'get_event_rankings', 'get_team_event_statuses', 'get_team_event_matches',
    'get_event_standings', 'get_event_ratings',
}

# Seconds a copy counts as fresh; anything not listed uses CacheService.DEFAULT_TTL.
# Event matches drive "what's next", so they go stale fastest; rankings move after every match.
TTLS = {'get_event_matches': 60, 'get_event_rankings': 120}
RETRY_AFTER_FAILURE = 30

_refreshing = set()     # cache keys with a background fetch under way
_lock = threading.Lock()


def run_in_background(task):
    """Run `task()` on a thread, inside the app. Tests replace this to run tasks themselves."""
    app = current_app._get_current_object()

    def run():
        with app.app_context():
            task()

    threading.Thread(target=run, daemon=True).start()


class CachedProvider:
    """Looks like the wrapped provider. Treat results as read-only."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if name not in CACHED_METHODS:
            return attr

        def cached(*args):
            key = self._key(name, args)
            entry = CacheService.peek(key)
            if entry is None:
                self._fetch(key, name, attr, args)          # nothing to show yet: wait this once
            elif entry['expires'] <= time.time():
                self._refresh_in_background(key, name, attr, args)
            return CacheService.peek(key)['value']

        return cached

    def last_copy(self, name, *args):
        """A cached read that never waits for the source: None if it hasn't been
        read yet. A missing or out-of-date copy is fetched in the background."""
        key = self._key(name, args)
        entry = CacheService.peek(key)
        if entry is None or entry['expires'] <= time.time():
            self._refresh_in_background(key, name, getattr(self._inner, name), args)
        return entry['value'] if entry else None

    def freshness(self, name, *args):
        """How current a cached read is: {'fetched_at': unix time or None, 'failing': bool}.
        None if it hasn't been read yet."""
        entry = CacheService.peek(self._key(name, args))
        return {'fetched_at': entry['fetched_at'], 'failing': entry['failing']} if entry else None

    def _key(self, name, args):
        return ':'.join(['provider', self._inner.league, name, *map(str, args)])

    def _fetch(self, key, name, attr, args):
        with watch_failures() as failures:
            value = attr(*args)
        if not failures:
            CacheService.set(key, value, ttl=TTLS.get(name))
            return
        # Couldn't reach the source. Keep the last good copy if there is one;
        # otherwise remember the empty answer briefly so a struggling API isn't hammered.
        if CacheService.peek(key) is None:
            CacheService.set(key, value, ttl=RETRY_AFTER_FAILURE)
            CacheService.peek(key)['fetched_at'] = None
        CacheService.set_failed(key, RETRY_AFTER_FAILURE)

    def _refresh_in_background(self, key, name, attr, args):
        with _lock:
            if key in _refreshing:
                return
            _refreshing.add(key)

        def task():
            try:
                self._fetch(key, name, attr, args)
            finally:
                _refreshing.discard(key)

        run_in_background(task)
