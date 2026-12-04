"""The frame: assets, the shell every page shares, and the rules that keep it clean."""
import re
from pathlib import Path

import pytest

from web.models import Event, User

ROOT = Path(__file__).parent.parent
TEMPLATES = sorted((ROOT / 'templates').rglob('*.html'))
SCRIPTS = sorted((ROOT / 'static' / 'js').glob('*.js'))
CSS = (ROOT / 'static' / 'css' / 'app.css').read_text()
SPRITE = (ROOT / 'static' / 'icons.svg').read_text()

# Classes that are hooks for scripts or tests, or styled by the <style> in base.html
UNSTYLED = {'is-extra', 'scout-field', 'next-tab-btn', 'tab-content', 'priority-badge-ally', 'alert-secondary',
            'boot-slow', 'boot-stuck', 'robot-body', 'robot-sweat', 'robot-sweat-late'}


def _strip_jinja(text):
    return re.sub(r'\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}', ' ', text, flags=re.S)


# --- Assets ---

def test_static_urls_are_fingerprinted_and_cached_forever(authed_client):
    page = authed_client.get('/home').get_data(as_text=True)
    url = re.search(r'href="(/static/css/app\.css\?v=\w+)"', page).group(1)
    assert authed_client.get(url).headers['Cache-Control'] == 'public, max-age=31536000, immutable'


def test_unversioned_static_file_is_not_cached_forever(client):
    assert 'immutable' not in client.get('/static/css/app.css').headers.get('Cache-Control', '')


def test_pages_and_static_files_are_compressed(authed_client):
    for url in ('/home', '/static/css/app.css?v=x', '/static/icons.svg?v=x'):
        resp = authed_client.get(url, headers={'Accept-Encoding': 'br'})
        assert resp.headers.get('Content-Encoding') == 'br', url


def test_every_asset_comes_from_this_site():
    for path in TEMPLATES:
        assert not re.search(r'(src|href)="https?://[^"]*\.(css|js|woff2?)', path.read_text()), path.name


def test_every_icon_used_is_in_the_sprite():
    used = set()
    for path in TEMPLATES + SCRIPTS:
        used |= set(re.findall(r"""\bicon\(['"]([a-z0-9-]+)['"]""", path.read_text()))
    used |= {'stopwatch', 'binoculars'}     # passed as icon_name to next_match_banner
    used -= {'name'}                        # the placeholder in the style guide's how-to text
    missing = {name for name in used if f'<symbol id="{name}"' not in SPRITE}
    assert not missing, f'add to tools/build_icons.py and rebuild: {sorted(missing)}'


# --- Templates stay on-pattern ---

@pytest.mark.parametrize('path', TEMPLATES, ids=lambda p: str(p.relative_to(ROOT / 'templates')))
def test_template_is_on_pattern(path):
    text = path.read_text()
    name = path.name
    if name != 'base.html':
        assert not re.search(r'<script(?![^>]*\bsrc=)', text), 'scripts go in static/js'
        assert '<style' not in text, 'styles go in static/css/app.css'
        assert "url_for('static'" not in text, 'use static_url() so the file can be cached'
    # style="" is only for values that come from data (a bar's width, a confidence level)
    for style in re.findall(r'style="([^"]*)"', text):
        assert '{{' in style, f'move style="{style}" into app.css'
    assert 'data-bs-' not in text and 'class="bi ' not in text


def test_every_class_used_is_defined_in_the_stylesheet():
    defined = set(re.findall(r'\.([a-zA-Z][\w-]*)', CSS))
    unknown = {}
    for path in TEMPLATES + SCRIPTS:
        for classes in re.findall(r'class="([^"]*)"', path.read_text()):
            for name in _strip_jinja(classes).split():
                if re.fullmatch(r'[a-zA-Z][\w-]*[a-zA-Z0-9]', name) and name not in defined | UNSTYLED:
                    unknown.setdefault(name, path.name)
    assert not unknown, f'not in app.css (see /styleguide for what exists): {unknown}'


def test_styleguide_renders(client):
    assert client.get('/styleguide').status_code == 200


# --- Waiting ---

def test_every_page_carries_the_waiting_messages(authed_client):
    page = authed_client.get('/home').get_data(as_text=True)
    assert 'Loading ScoutPro…' in page          # first-visit splash, in the HTML itself
    assert 'id="busy"' in page and 'data-slow=' in page and 'data-stuck=' in page
    assert page.index('class="boot"') < page.index('rel="stylesheet"'), 'splash must come before the stylesheet'


def test_long_waits_always_say_nothing_is_broken():
    waiting = (ROOT / 'templates' / 'components' / 'waiting.html').read_text()
    stuck = re.search(r'set STUCK_QUIPS = \[(.*?)\] %}', waiting, re.S).group(1)
    quips = re.findall(r'"([^"]+)"', stuck)
    assert quips and all(q.startswith('Not broken, just slow, like ') for q in quips)


# --- Staying signed in ---

def test_session_survives_a_browser_restart(client, seeded_app):
    with seeded_app.app_context():
        user_id, event_id = User.query.first().id, Event.query.first().id
    client.get('/login')                                    # the only home team is picked for us
    client.get(f'/login?select_user={user_id}')
    resp = client.get(f'/events?event_id={event_id}')
    assert resp.headers['Location'] == '/home'
    cookie = next(h for h in resp.headers.getlist('Set-Cookie') if h.startswith('session='))
    assert 'Expires=' in cookie
