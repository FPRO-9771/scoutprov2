"""The frame: assets, the shell every page shares, and the rules that keep it clean."""
import json
import re
from pathlib import Path

import pytest

from web.extensions import db
from web.models import Event, Match, Outcome, User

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
    used |= {'stopwatch', 'binoculars'}     # passed as icon_name to next_match_banner (templates/_priority.html)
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


# --- Saving with a weak signal (static/js/outbox.js sends reports in the background) ---

OUTBOX = {'X-Outbox': '1'}


def _match_id(app):
    with app.app_context():
        return Match.query.first().id


def test_report_from_the_outbox_is_saved_and_acknowledged(authed_client, seeded_app):
    url = f'/scout/match/{_match_id(seeded_app)}/team/1234'
    resp = authed_client.post(url, data='teleop_balls=4&teleop_defense=0', headers=OUTBOX,
                              content_type='application/x-www-form-urlencoded')
    assert (resp.status_code, resp.get_json()) == (200, {'ok': True})
    with seeded_app.app_context():
        assert Outcome.query.one().scouting_data['teleop_balls'] == 4


def test_sending_a_report_twice_keeps_one(authed_client, seeded_app):
    url = f'/scout/match/{_match_id(seeded_app)}/team/1234'
    for fuel in ('2', '5'):
        authed_client.post(url, data={'teleop_balls': fuel}, headers=OUTBOX)
    with seeded_app.app_context():
        assert Outcome.query.one().scouting_data['teleop_balls'] == 5


def test_robot_report_from_the_outbox(authed_client):
    resp = authed_client.post('/scout/robot/1234', data={'drive_system': 'swerve'}, headers=OUTBOX)
    assert resp.get_json() == {'ok': True}


def test_form_post_without_the_outbox_still_redirects(authed_client, seeded_app):
    match_id = _match_id(seeded_app)
    resp = authed_client.post(f'/scout/match/{match_id}/team/1234', data={'teleop_balls': '3'})
    assert resp.status_code == 302 and resp.headers['Location'] == f'/scout/matches#m{match_id}'


def test_outbox_is_told_when_signed_out_instead_of_redirected(client, seeded_app):
    resp = client.post(f'/scout/match/{_match_id(seeded_app)}/team/1234', data={}, headers=OUTBOX)
    assert resp.status_code == 401
    with seeded_app.app_context():
        assert Outcome.query.count() == 0


def test_outbox_is_told_when_no_event_is_picked(authed_client, seeded_app):
    with authed_client.session_transaction() as sess:
        sess.pop('event_id')
    resp = authed_client.post(f'/scout/match/{_match_id(seeded_app)}/team/1234', data={}, headers=OUTBOX)
    assert resp.status_code == 401


def test_outbox_report_for_a_missing_match_is_refused(authed_client):
    assert authed_client.post('/scout/match/9999/team/1234', data={}, headers=OUTBOX).status_code == 404


def test_scouting_forms_use_the_outbox(authed_client, seeded_app):
    match_id = _match_id(seeded_app)
    match_form = authed_client.get('/scout/match-form').get_data(as_text=True)
    assert 'data-outbox="Team {team} in match {number}"' in match_form
    assert 'data-next="/scout/matches#m{match}"' in match_form
    robot_form = authed_client.get('/scout/robot-form').get_data(as_text=True)
    assert 'data-outbox="Team {team}\'s robot"' in robot_form and 'data-next="/scout/robots"' in robot_form
    assert 'data-address="/scout/robot/{team}" data-changes-only' in robot_form
    assert 'data-address="/scout/match/{match}/team/{team}" data-changes-only' in match_form
    assert 'name="_changes_only"' in robot_form and 'name="_changes_only"' in match_form


# --- Scouting any match with no signal: the phone keeps the match list and one form ---

def test_match_list_carries_every_match_and_its_teams(authed_client, seeded_app):
    """Picking a match and a robot must need no further request."""
    page = authed_client.get('/scout/matches').get_data(as_text=True)
    match_id = _match_id(seeded_app)
    assert f'href="#m{match_id}" data-match="{match_id}" data-number="1"' in page
    assert 'data-red="9771,1234,5678"' in page
    assert 'data-blue=""' in page               # teams we have no record of can't be scouted
    assert '"1234": "TestBot"' in page
    assert 'data-form="/scout/match-form"' in page


def test_match_list_shows_who_is_already_scouted(authed_client, seeded_app):
    match_id = _match_id(seeded_app)
    authed_client.post(f'/scout/match/{match_id}/team/1234', data={'teleop_balls': '3'}, headers=OUTBOX)
    assert """data-counts='{"1234": 1}'""" in authed_client.get('/scout/matches').get_data(as_text=True)


def test_match_list_carries_who_to_scout_next(authed_client, seeded_app):
    """The tiers come from PriorityService.scouting_plan; the page only shows them."""
    match_id = _match_id(seeded_app)
    plan = lambda page: json.loads(re.search(r"data-plan='([^']*)'", page).group(1))

    page = authed_client.get('/scout/matches').get_data(as_text=True)
    assert plan(page)['1234'] == {'reports': 0, 'tier': 1, 'role': 'A', 'meet_in': 1}
    assert 'match-btn btn-outline-secondary priority-tile ' in page     # thin teams, but in our own match
    grid = page[page.index('id="match-grid"'):page.index('class="icon-key')]
    assert 'priority-flame' not in grid and 'priority-flame' in page       # only in the key under it
    assert '5 teams short of 2 reports' in page
    assert 'data-pips data-label="{reports} of 2 matches scouted"' in page

    authed_client.post(f'/scout/match/{match_id}/team/1234', data={'teleop_balls': '3'}, headers=OUTBOX)
    assert plan(authed_client.get('/scout/matches').get_data(as_text=True))['1234']['reports'] == 1
    assert '5 teams short of 2 reports' in authed_client.get('/home').get_data(as_text=True)


def test_match_form_names_no_robot_and_saves_where_it_says(authed_client, seeded_app):
    """One form for every robot: the phone fills in which from the page's address."""
    match_id = _match_id(seeded_app)
    page = authed_client.get(f'/scout/match-form?match={match_id}&number=1&team=1234').get_data(as_text=True)
    assert 'Team 1234' not in page and 'data-fill="Team {team}"' in page

    address = re.search(r'data-address="([^"]*)"', page).group(1)
    url = address.replace('{match}', str(match_id)).replace('{team}', '1234')
    assert authed_client.post(url, data={'teleop_balls': '3'}, headers=OUTBOX).get_json() == {'ok': True}
    assert 'teleop_balls=3' in authed_client.get(f'{url}/report').get_json()['body']


def test_no_earlier_report_is_an_empty_answer(authed_client, seeded_app):
    assert authed_client.get(f'/scout/match/{_match_id(seeded_app)}/team/1234/report').get_json() == {'body': ''}


def test_addresses_from_before_still_lead_somewhere(authed_client, seeded_app):
    match_id = _match_id(seeded_app)
    assert authed_client.get(f'/scout/match/{match_id}').headers['Location'] == f'/scout/matches#m{match_id}'
    assert (authed_client.get(f'/scout/match/{match_id}/team/1234').headers['Location']
            == f'/scout/match-form?match={match_id}&number=1&team=1234')
    assert authed_client.get('/scout/robot/1234').headers['Location'] == '/scout/robot-form?team=1234'


def test_pages_ask_for_the_scouting_pages_to_be_kept(authed_client):
    assert ('data-keep-pages="/scout/matches /scout/match-form /scout/robots /scout/robot-form /home"'
            in authed_client.get('/home').get_data(as_text=True))
    assert 'data-keep-pages' not in authed_client.get('/offline').get_data(as_text=True)


def test_header_badge_and_list_for_reports_not_sent_yet(authed_client):
    """A mentor checks a phone by its header: the badge is there only while reports are."""
    page = authed_client.get('/home').get_data(as_text=True)
    assert 'id="outbox-badge" hidden' in page and 'data-open-dialog="#outbox-dialog"' in page
    assert 'id="outbox-dialog"' in page and 'data-outbox-send' in page
    offline = authed_client.get('/offline').get_data(as_text=True)
    assert 'id="outbox-badge"' not in offline and 'id="outbox-dialog"' in offline   # outbox.js needs the dialog


def test_header_keeps_who_and_where_and_the_menu_holds_the_rest(authed_client):
    page = authed_client.get('/home').get_data(as_text=True)
    header = page[page.index('<nav class="navbar">'):page.index('</nav>')]
    menu = header[header.index('<details class="nav-menu">'):header.index('</details>')]
    assert header.index('<details class="nav-menu">') < header.index('class="brand-logo"')
    for link in ('/switch-team', '/events', '/logout'):
        assert f'href="{link}"' in menu and f'href="{link}"' not in header.replace(menu, '')
    assert 'nav-user' in header.replace(menu, '')
    # ...and the way to anywhere without the Back button: team search and the home page's buttons
    assert 'action="/teams/search"' in menu
    for link in ('/matches/prep', '/scout/matches', '/scout/robots', '/analytics'):
        assert f'href="{link}' in menu
    assert 'nav-menu' not in authed_client.get('/offline').get_data(as_text=True)   # its links need a signal


def test_lists_can_mark_robots_whose_reports_are_not_sent_yet(authed_client):
    assert 'data-outbox-mark="/scout/robot/1234" hidden' in authed_client.get('/scout/robots').get_data(as_text=True)
    assert 'data-outbox-mark="" hidden' in authed_client.get('/scout/matches').get_data(as_text=True)


def test_service_worker_keeps_one_copy_of_the_match_form(authed_client):
    worker = authed_client.get('/sw.js').get_data(as_text=True)
    assert "ANY_ROBOT_PAGES = ['/scout/match-form', '/scout/robot-form']" in worker
    assert 'match-picker.js' in worker


# --- Service worker and offline page ---

def test_service_worker_is_served_fresh_from_the_top_level(authed_client):
    resp = authed_client.get('/sw.js')
    assert resp.status_code == 200
    assert resp.headers['Content-Type'].startswith('text/javascript')
    assert resp.headers['Cache-Control'] == 'no-cache'
    script = resp.get_data(as_text=True)
    for name in ('css/app.css', 'js/app.js', 'js/outbox.js', 'js/scout-fields.js', 'icons.svg'):
        assert re.search(rf'/static/{re.escape(name)}\?v=\w+', script), name


def test_service_worker_changes_when_an_asset_does(app, client, monkeypatch):
    from web import assets
    before = client.get('/sw.js').get_data(as_text=True)
    monkeypatch.setattr(assets, '_fingerprint', lambda filename: 'changed')
    assert client.get('/sw.js').get_data(as_text=True) != before


def test_offline_page_needs_no_login_and_names_nobody(authed_client):
    page = authed_client.get('/offline').get_data(as_text=True)
    assert 'No signal right now' in page and 'anything you saved is safe' in page
    assert 'testscout' not in page and 'data-user-id' not in page


def test_app_still_opens_and_leads_to_scouting_with_no_signal(authed_client):
    """A phone that opened the app once has Home saved; anywhere it has no copy
    of, the offline page still leads to the scouting lists it keeps."""
    offline = authed_client.get('/offline').get_data(as_text=True)
    assert 'href="/scout/matches"' in offline and 'href="/scout/robots"' in offline
    script = authed_client.get('/sw.js').get_data(as_text=True)
    assert "url.pathname === '/' ? savedHome() : offlinePage()" in script
