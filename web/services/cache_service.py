import time


class CacheService:
    """In-memory cache, one per server process: external API responses, and the
    scouting leaderboard every page's header reads.

    An entry is kept after it goes out of date, so the last good copy can still
    be shown while a new one is fetched (see web/providers/cached.py).
    """

    _cache = {}
    DEFAULT_TTL = 300  # 5 minutes

    @classmethod
    def get(cls, key):
        """The cached value if it is still in date, else None."""
        entry = cls._cache.get(key)
        return entry['value'] if entry and entry['expires'] > time.time() else None

    @classmethod
    def peek(cls, key):
        """The whole entry, in date or not: {value, fetched_at, expires, failing}. None if never set."""
        return cls._cache.get(key)

    @classmethod
    def set(cls, key, value, ttl=None):
        now = time.time()
        cls._cache[key] = {
            'value': value,
            'fetched_at': now,
            'expires': now + (ttl or cls.DEFAULT_TTL),
            'failing': False,
        }

    @classmethod
    def set_failed(cls, key, retry_in):
        """A fetch failed: keep whatever value there was, and don't try again for `retry_in` seconds."""
        entry = cls._cache.setdefault(key, {'value': None, 'fetched_at': None})
        entry['expires'] = time.time() + retry_in
        entry['failing'] = True

    @classmethod
    def drop(cls, key):
        cls._cache.pop(key, None)

    @classmethod
    def clear(cls):
        cls._cache.clear()
