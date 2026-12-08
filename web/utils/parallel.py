"""Running the same slow call for many things side by side."""
from concurrent.futures import ThreadPoolExecutor

from flask import current_app


def in_parallel(fn, items, workers=16):
    """[fn(item) for item in items], run side by side inside the app, so reading
    from a data provider for many teams or events costs about one round-trip
    rather than one each. `fn` must not touch ORM objects."""
    items = list(items)
    if not items:
        return []
    app = current_app._get_current_object()

    def run(item):
        with app.app_context():
            return fn(item)

    with ThreadPoolExecutor(max_workers=min(len(items), workers)) as pool:
        return list(pool.map(run, items))
