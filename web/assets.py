"""Static assets: versioned URLs that phones can cache forever, and icons.

`static_url('css/app.css')` adds a fingerprint of the file's contents, so a
changed file gets a new URL and an unchanged one is never downloaded twice.
"""
import hashlib
from pathlib import Path

from flask import current_app, request, url_for
from markupsafe import Markup, escape

ONE_YEAR = 60 * 60 * 24 * 365

_fingerprints = {}  # filename -> (mtime, fingerprint)


def _fingerprint(filename):
    path = Path(current_app.static_folder) / filename
    mtime = path.stat().st_mtime
    cached = _fingerprints.get(filename)
    if not cached or cached[0] != mtime:
        cached = (mtime, hashlib.sha1(path.read_bytes()).hexdigest()[:10])
        _fingerprints[filename] = cached
    return cached[1]


def static_url(filename):
    return url_for('static', filename=filename, v=_fingerprint(filename))


# Everything a page needs to work with no signal; the service worker keeps a copy
OFFLINE_FILES = ['css/app.css', 'js/app.js', 'js/outbox.js', 'js/scout-fields.js', 'js/match-picker.js',
                 'js/remote-summary.js', 'js/event-ranks.js',
                 'icons.svg', 'fonts/gpro-brand.woff2']


def offline_assets():
    return [static_url(filename) for filename in OFFLINE_FILES]


def offline_version():
    """Changes whenever any of those files does, so phones fetch the new set."""
    return hashlib.sha1(''.join(_fingerprint(f) for f in OFFLINE_FILES).encode()).hexdigest()[:10]


def icon(name, classes=''):
    """Inline reference to one icon in static/icons.svg (see tools/build_icons.py)."""
    return Markup(
        f'<svg class="icon {escape(classes)}" aria-hidden="true">'
        f'<use href="{static_url("icons.svg")}#{escape(name)}"></use></svg>'
    )


def cache_fingerprinted_static(response):
    """A fingerprinted static file never changes, so it never needs re-checking."""
    if request.endpoint == 'static' and request.args.get('v') and response.status_code == 200:
        response.cache_control.no_cache = None
        response.cache_control.public = True
        response.cache_control.max_age = ONE_YEAR
        response.cache_control.immutable = True
    return response


def init_app(app):
    app.jinja_env.globals.update(static_url=static_url, icon=icon)
    app.after_request(cache_fingerprinted_static)
