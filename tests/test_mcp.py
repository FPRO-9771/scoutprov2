"""Claude's way in: signing in (web/routes/oauth.py) and the /mcp endpoint (web/mcp)."""
import base64
import hashlib
import json
import time
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.fake_provider import FakeProvider
from web import providers
from web.extensions import db
from web.models import Event, Game, Match, Outcome, Robot, Team, User
from web.providers.base import ExtEvent, ExtMatch, ExtRating, ExtStanding
from web.services import import_service, oauth_service
from web.services.cache_service import CacheService
from web.services.oauth_service import OAuthService

CLAUDE_CALLBACK = 'https://claude.ai/api/mcp/auth_callback'
VERIFIER = 'a-code-verifier-that-is-long-enough-to-be-one-0123456789'
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b'=').decode()
MENTOR_EMAIL = 'mentor@example.com'


@pytest.fixture
def mcp_app(app, monkeypatch):
    """An FTC event with a game definition, one match, a mentor who may connect
    and a scout who may not. Team 101 is the home team. Google answers with whatever
    `app.google_email` is, and FTC's data provider is `app.provider`, a fake."""
    app.config.update(GOOGLE_CLIENT_ID='google-id', GOOGLE_CLIENT_SECRET='google-secret',
                      LEAD_MENTOR_EMAILS=frozenset())
    app.provider = FakeProvider()
    app.provider.league = 'ftc'
    monkeypatch.setitem(providers.ADAPTERS, 'ftc', lambda: app.provider)
    CacheService.clear()
    import_service._synced.clear()
    game = Game(name='BioBuzz', league='ftc', score_config=[])
    teams = [Team(league='ftc', number=n, name=f'Team {n}', is_home=n == 101)
             for n in (101, 102, 103, 104)]
    db.session.add_all([game, *teams,
                        User(username='Mentor', email=MENTOR_EMAIL), User(username='Scout')])
    db.session.commit()
    event = Event(game_id=game.id, name='Test Qualifier', external_key='2026:TEST')
    event.teams.extend(teams)
    db.session.add(event)
    db.session.commit()
    db.session.add(Match(event_id=event.id, number=1, red_teams=[101, 102], blue_teams=[103, 104]))
    db.session.commit()

    app.google_email = MENTOR_EMAIL
    monkeypatch.setattr(OAuthService, 'google_email', staticmethod(lambda code, url: app.google_email))
    oauth_service._used_codes.clear()
    return app


def _register(client, redirect_uri=CLAUDE_CALLBACK):
    return client.post('/oauth/register', json={'redirect_uris': [redirect_uri], 'client_name': 'Claude'})


def _authorize(client, client_id, redirect_uri=CLAUDE_CALLBACK, **changes):
    query = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': redirect_uri,
             'code_challenge': CHALLENGE, 'code_challenge_method': 'S256', 'state': 'xyz', **changes}
    return client.get('/oauth/authorize', query_string=query)


def _code(client, client_id):
    """Through our authorize page, Google, and back: the code Claude is handed."""
    to_google = _authorize(client, client_id)
    state = parse_qs(urlsplit(to_google.headers['Location']).query)['state'][0]
    back = client.get('/oauth/google/callback', query_string={'state': state, 'code': 'from-google'})
    return back, parse_qs(urlsplit(back.headers.get('Location', '')).query)


def _redeem(client, client_id, code, verifier=VERIFIER):
    return client.post('/oauth/token', data={
        'grant_type': 'authorization_code', 'code': code, 'client_id': client_id,
        'redirect_uri': CLAUDE_CALLBACK, 'code_verifier': verifier})


@pytest.fixture
def tokens(mcp_app):
    client = mcp_app.test_client()
    client_id = _register(client).json['client_id']
    _, params = _code(client, client_id)
    return {'client_id': client_id, **_redeem(client, client_id, params['code'][0]).json}


@pytest.fixture
def rpc(mcp_app, tokens):
    """Send one MCP message as the mentor; returns the response."""
    client = mcp_app.test_client()

    def send(method, params=None, message_id=1):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if message_id is not None:
            message['id'] = message_id
        return client.post('/mcp', json=message,
                           headers={'Authorization': f"Bearer {tokens['access_token']}"})
    return send


@pytest.fixture
def call(rpc):
    """Call a tool; returns (its answer, whether it was an error)."""
    def call_tool(name, /, **arguments):
        result = rpc('tools/call', {'name': name, 'arguments': arguments}).json['result']
        text = result['content'][0]['text']
        return (text if result['isError'] else json.loads(text)), result['isError']
    return call_tool


# --- Signing in ---

def test_mcp_without_a_token_says_where_to_sign_in(mcp_app):
    client = mcp_app.test_client()
    resp = client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    assert resp.status_code == 401
    assert resp.headers['WWW-Authenticate'] == \
        'Bearer resource_metadata="http://localhost/.well-known/oauth-protected-resource"'

    resource = client.get('/.well-known/oauth-protected-resource').json
    assert resource['resource'] == 'http://localhost/mcp'
    server = client.get('/.well-known/oauth-authorization-server').json
    assert server['issuer'] == resource['authorization_servers'][0]
    assert server['code_challenge_methods_supported'] == ['S256']
    assert server['registration_endpoint'].endswith('/oauth/register')


def test_addresses_are_https_behind_cloud_run(mcp_app):
    resp = mcp_app.test_client().get('/.well-known/oauth-authorization-server',
                                     headers={'X-Forwarded-Proto': 'https', 'Host': 'scout.example'})
    assert resp.json['token_endpoint'] == 'https://scout.example/oauth/token'


def test_mentor_signs_in_and_gets_tokens(mcp_app, tokens):
    assert tokens['token_type'] == 'Bearer'
    assert OAuthService.user_for_token(tokens['access_token']).username == 'Mentor'
    # A refresh token is not an access token
    assert OAuthService.user_for_token(tokens['refresh_token']) is None


def test_code_goes_back_to_claude_with_its_state(mcp_app):
    client = mcp_app.test_client()
    back, params = _code(client, _register(client).json['client_id'])
    assert back.headers['Location'].startswith(CLAUDE_CALLBACK + '?')
    assert params['state'] == ['xyz']


def test_code_says_who_issued_it(mcp_app):
    """ChatGPT keeps one fixed redirect address only for servers that send `iss` (RFC 9207)."""
    client = mcp_app.test_client()
    server = client.get('/.well-known/oauth-authorization-server').json
    assert server['authorization_response_iss_parameter_supported'] is True
    _, params = _code(client, _register(client).json['client_id'])
    assert params['iss'] == [server['issuer']]


@pytest.mark.parametrize('redirect_uri', [
    'https://chatgpt.com/connector_platform_oauth_redirect', 'https://chatgpt.com/connector/oauth/abc123'])
def test_chatgpt_can_register(mcp_app, redirect_uri):
    client = mcp_app.test_client()
    resp = _register(client, redirect_uri)
    assert resp.status_code == 201
    assert _authorize(client, resp.json['client_id'], redirect_uri).status_code == 302


def test_someone_not_on_the_list_is_turned_away(mcp_app):
    client = mcp_app.test_client()
    mcp_app.google_email = 'stranger@example.com'
    back, params = _code(client, _register(client).json['client_id'])
    assert back.status_code == 403
    assert b'stranger@example.com is not on the list' in back.data
    assert b'href="/connect"' in back.data
    assert 'code' not in params


def test_email_match_ignores_case(mcp_app):
    client = mcp_app.test_client()
    mcp_app.google_email = 'Mentor@Example.com'
    back, params = _code(client, _register(client).json['client_id'])
    assert 'code' in params


@pytest.mark.parametrize('redirect_uri', [
    'https://evil.example/callback', 'http://claude.ai/api/mcp/auth_callback', 'not a url'])
def test_only_claude_or_this_computer_can_register(mcp_app, redirect_uri):
    resp = _register(mcp_app.test_client(), redirect_uri)
    assert resp.status_code == 400
    assert resp.json['error'] == 'invalid_redirect_uri'


def test_a_program_on_this_computer_may_pick_its_port(mcp_app):
    client = mcp_app.test_client()
    client_id = _register(client, 'http://localhost/callback').json['client_id']
    assert _authorize(client, client_id, 'http://localhost:53124/callback').status_code == 302
    assert _authorize(client, client_id, 'http://localhost:53124/elsewhere').status_code == 400


def test_authorize_refuses_a_redirect_the_client_did_not_register(mcp_app):
    client = mcp_app.test_client()
    client_id = _register(client).json['client_id']
    resp = _authorize(client, client_id, 'https://claude.com/api/mcp/auth_callback')
    assert resp.status_code == 400
    assert _authorize(client, 'made-up-client').status_code == 400


def test_authorize_needs_pkce(mcp_app):
    client = mcp_app.test_client()
    resp = _authorize(client, _register(client).json['client_id'], code_challenge='')
    assert 'error=invalid_request' in resp.headers['Location']


def test_authorize_without_google_set_up(mcp_app):
    mcp_app.config['GOOGLE_CLIENT_ID'] = None
    client = mcp_app.test_client()
    assert _authorize(client, _register(client).json['client_id']).status_code == 503


def test_code_needs_its_verifier_and_works_once(mcp_app):
    client = mcp_app.test_client()
    client_id = _register(client).json['client_id']
    _, params = _code(client, client_id)
    code = params['code'][0]

    wrong = _redeem(client, client_id, code, verifier='not-the-verifier')
    assert (wrong.status_code, wrong.json['error']) == (400, 'invalid_grant')
    assert _redeem(client, client_id, code).status_code == 200
    assert _redeem(client, client_id, code).json['error'] == 'invalid_grant'


def test_refresh_gives_new_tokens(mcp_app, tokens):
    client = mcp_app.test_client()
    resp = client.post('/oauth/token', data={'grant_type': 'refresh_token',
                                             'refresh_token': tokens['refresh_token'],
                                             'client_id': tokens['client_id']})
    assert OAuthService.user_for_token(resp.json['access_token']).username == 'Mentor'
    # ...but not with an access token, or for another client
    for token, client_id in ((tokens['access_token'], tokens['client_id']),
                             (tokens['refresh_token'], 'another-client')):
        resp = client.post('/oauth/token', data={'grant_type': 'refresh_token',
                                                 'refresh_token': token, 'client_id': client_id})
        assert resp.json['error'] == 'invalid_grant'


def test_clearing_the_email_ends_access_at_once(mcp_app, tokens, rpc):
    assert rpc('tools/list').status_code == 200
    User.query.filter_by(username='Mentor').one().email = None
    db.session.commit()
    assert rpc('tools/list').status_code == 401
    resp = mcp_app.test_client().post('/oauth/token', data={
        'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'],
        'client_id': tokens['client_id']})
    assert resp.json['error'] == 'invalid_grant'


def test_forged_and_expired_tokens_are_refused(mcp_app, tokens, monkeypatch):
    assert OAuthService.user_for_token(tokens['access_token'] + 'x') is None
    assert OAuthService.user_for_token('') is None
    monkeypatch.setattr(oauth_service, 'ACCESS_SECONDS', -1)
    assert OAuthService.user_for_token(tokens['access_token']) is None


# --- The protocol ---

def test_initialize_agrees_a_version(rpc):
    result = rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                'clientInfo': {'name': 'test', 'version': '1'}}).json['result']
    assert result['protocolVersion'] == '2025-06-18'
    assert result['capabilities'] == {'tools': {}}
    assert result['serverInfo']['name'] == 'scoutpro'
    # A version we don't know: we answer with the newest we do
    assert rpc('initialize', {'protocolVersion': '1999-01-01'}).json['result']['protocolVersion'] \
        == '2025-11-25'


def test_notifications_get_no_reply(rpc):
    resp = rpc('notifications/initialized', message_id=None)
    assert (resp.status_code, resp.data) == (202, b'')


def test_ping_and_unknown_method(rpc):
    assert rpc('ping').json == {'jsonrpc': '2.0', 'id': 1, 'result': {}}
    assert rpc('resources/list').json['error']['code'] == -32601


def test_get_is_not_offered(mcp_app):
    assert mcp_app.test_client().get('/mcp').status_code == 405


def test_tools_are_listed_with_what_they_take(rpc):
    tools = {t['name']: t for t in rpc('tools/list').json['result']['tools']}
    assert set(tools) == {'list_events', 'get_event', 'get_scouting_fields', 'get_team',
                          'get_event_stats', 'get_pit_reports', 'get_event_rankings',
                          'get_field_strength', 'get_next_match',
                          'get_match',
                          'get_scouting_priorities', 'save_pit_report', 'save_match_report'}
    assert tools['get_next_match']['inputSchema']['required'] == ['event_id']
    assert tools['list_events']['inputSchema']['required'] == []
    assert tools['get_team']['inputSchema']['required'] == ['event_id', 'team_number']
    assert tools['get_team']['annotations'] == {'readOnlyHint': True}
    assert tools['save_match_report']['annotations'] == {'readOnlyHint': False}


# --- Who can connect ---

@pytest.fixture
def lead(mcp_app):
    mcp_app.config['LEAD_MENTOR_EMAILS'] = frozenset({MENTOR_EMAIL})


def test_only_a_lead_mentor_is_offered_the_user_tools(mcp_app, rpc, call):
    names = lambda: {t['name'] for t in rpc('tools/list').json['result']['tools']}
    assert not {'list_users', 'set_user_email'} & names()
    assert call('list_users') == ('Only a lead mentor can do this.', True)
    assert call('set_user_email', name='Scout', email='scout@example.com')[1] is True
    assert User.query.filter_by(username='Scout').one().email is None

    mcp_app.config['LEAD_MENTOR_EMAILS'] = frozenset({MENTOR_EMAIL})
    assert {'list_users', 'set_user_email'} <= names()


def test_lead_mentor_lets_someone_connect_and_takes_it_away(mcp_app, lead, call):
    assert call('list_users') == ([{'name': 'Mentor', 'email': MENTOR_EMAIL}, {'name': 'Scout'}], False)

    # The name is found whatever its case, and the address is kept in lower case
    answer, failed = call('set_user_email', name='scout', email=' Scout@Example.com ')
    assert not failed
    assert answer == {'saved': True, 'name': 'Scout', 'email': 'scout@example.com', 'was': None}
    assert OAuthService.user_for_email('scout@example.com').username == 'Scout'

    answer, _ = call('set_user_email', name='Scout', email='')
    assert (answer['email'], answer['was']) == (None, 'scout@example.com')
    assert OAuthService.user_for_email('scout@example.com') is None


@pytest.mark.parametrize('arguments, complaint', [
    ({'name': 'Nobody', 'email': 'a@example.com'}, 'No one in ScoutPro is called "Nobody"'),
    ({'name': 'Scout', 'email': 'not-an-address'}, 'is not an email address'),
    ({'name': 'Scout', 'email': MENTOR_EMAIL}, 'already belongs to Mentor'),
    ({'name': 'Mentor', 'email': ''}, 'That is you'),
    ({'name': 'Scout'}, 'Missing: email.'),
])
def test_an_address_that_cannot_be_given_is_refused(mcp_app, lead, call, arguments, complaint):
    answer, failed = call('set_user_email', **arguments)
    assert failed and complaint in answer
    assert [u.email for u in User.query.order_by(User.username)] == [MENTOR_EMAIL, None]


def test_unknown_tool_and_bad_arguments(rpc, call):
    assert rpc('tools/call', {'name': 'drop_tables'}).json['error']['code'] == -32602
    assert call('get_event') == ('Missing: event_id.', True)
    assert call('get_event', event_id=1, colour='red') == ('Not an argument: colour.', True)
    assert call('get_event', event_id=99)[1] is True


# --- Reading ---

def test_list_events_and_get_event(call):
    events, _ = call('list_events')
    assert [(e['name'], e['league'], e['game']) for e in events] == [('Test Qualifier', 'ftc', 'BioBuzz')]
    assert call('list_events', league='frc') == ([], False)

    event, _ = call('get_event', event_id=events[0]['id'])
    assert [t['number'] for t in event['teams']] == [101, 102, 103, 104]
    assert event['matches'] == [{'number': 1, 'red': [101, 102], 'blue': [103, 104],
                                 'reports_per_team': {}}]


def test_scouting_fields_describe_both_forms(call):
    fields, _ = call('get_scouting_fields', event_id=1)
    drivetrain = next(f for f in fields['pit_report'] if f['key'] == 'drivetrain')
    assert drivetrain['type'] == 'choice'
    assert {'value': 'swerve', 'label': 'Swerve'} in drivetrain['options']
    assert any(f['key'] == 'teleop_cell_made' for f in fields['match_report'])


def test_pit_reports_for_the_whole_event_in_one_table(call):
    call('save_pit_report', event_id=1, team_number=103, answers={'drivetrain': 'tank', 'aiming': ['manual']})
    call('save_pit_report', event_id=1, team_number=101, answers={'drivetrain': 'swerve', 'drive_speed': 4})
    reports, failed = call('get_pit_reports', event_id=1)
    assert not failed
    fields, _ = call('get_scouting_fields', event_id=1)
    assert reports['columns'] == ['number', 'name'] + [f['key'] for f in fields['pit_report']]
    first, second = (dict(zip(reports['columns'], row)) for row in reports['rows'])
    assert (first['number'], first['drivetrain'], first['drive_speed']) == (101, 'swerve', 4)
    assert (second['number'], second['drivetrain'], second['aiming']) == (103, 'tank', ['manual'])
    assert reports['not_scouted'] == [[102, 'Team 102'], [104, 'Team 104']]

    some, _ = call('get_pit_reports', event_id=1, team_numbers=[103, 102])
    assert [row[0] for row in some['rows']] == [103] and some['not_scouted'] == [[102, 'Team 102']]
    assert call('get_pit_reports', event_id=1, team_numbers=[103, 999, 7]) == \
        ('Not at Test Qualifier: 7, 999', True)
    assert call('get_pit_reports', event_id=1, team_numbers=[])[1] is True


def test_event_stats_for_some_teams(call):
    for team, made in ((101, 4), (102, 9), (103, 2)):
        call('save_match_report', event_id=1, match_number=1, team_number=team,
             answers={'teleop_cell_made': made})
    everyone, _ = call('get_event_stats', event_id=1)
    some, _ = call('get_event_stats', event_id=1, team_numbers=[102, 104])
    assert [row[0] for row in some['rows']] == [102] and some['not_scouted'] == [[104, 'Team 104']]
    assert some.get('top_quarter_from') == everyone.get('top_quarter_from')     # still the whole event's


# --- The schedule and rankings, from the data provider ---

EVENT_KEY = '2026:TEST'


def _schedule(app, *matches):
    """Give the provider a schedule: (number, red, blue, played) each, an hour apart from now."""
    start = int(time.time())
    app.provider.event_matches[EVENT_KEY] = [
        ExtMatch(key=f'q{number}', level='qual', level_raw='qm', number=number, red=red, blue=blue,
                 completed=played, scheduled_time=start + 3600 * (number - 1))
        for number, red, blue, played in matches]


def test_get_event_brings_in_a_schedule_posted_since(mcp_app, call):
    _schedule(mcp_app, (1, [101, 102], [103, 104], True), (2, [103, 101], [102, 104], False))
    event, failed = call('get_event', event_id=1)
    assert not failed
    assert [(m['number'], m['red'], m['blue']) for m in event['matches']] == [
        (1, [101, 102], [103, 104]), (2, [103, 101], [102, 104])]
    assert event['schedule']['source'] == 'Fake Data Source' and not event['schedule']['failing']


def test_next_match_is_the_home_teams_first_unplayed_one(mcp_app, call):
    _schedule(mcp_app, (1, [101, 102], [103, 104], True), (2, [103, 101], [102, 104], False),
              (3, [101, 104], [102, 103], False))
    ours, failed = call('get_next_match', event_id=1)
    assert not failed
    assert (ours['team'], ours['match'], ours['alliance']) == (101, 2, 'red')
    assert (ours['partners'], ours['opponents']) == ([103], [102, 104])
    assert ours['starts_in_minutes'] == 60 and ours['starts_at'].endswith('+00:00')
    assert ours['schedule']['source'] == 'Fake Data Source' and not ours['schedule']['failing']

    theirs, _ = call('get_next_match', event_id=1, team_number=102)
    assert (theirs['match'], theirs['alliance'], theirs['partners']) == (2, 'blue', [104])


def test_next_match_when_there_is_none(mcp_app, call):
    _schedule(mcp_app, (1, [101, 102], [103, 104], True))
    done, _ = call('get_next_match', event_id=1)
    assert (done['match'], done['why']) == (None, 'Team 101 has no match left to play')

    Match.query.delete()
    db.session.commit()
    mcp_app.provider.event_matches.clear()
    CacheService.clear()
    unpublished, _ = call('get_next_match', event_id=1)
    assert 'No match schedule' in unpublished['why']


def test_our_team_must_be_clear(mcp_app, call):
    Team.query.filter_by(number=101).one().is_home = False
    db.session.commit()
    text, failed = call('get_next_match', event_id=1)
    assert failed and 'give team_number' in text
    assert call('get_next_match', event_id=1, team_number=999) == ('Team 999 is not at Test Qualifier', True)


def test_match_puts_both_alliances_side_by_side(mcp_app, call):
    _schedule(mcp_app, (1, [101, 102], [103, 104], False))
    mcp_app.provider.rankings[EVENT_KEY] = {101: 2}
    mcp_app.provider.standings.update({'later': {101: ExtStanding(rank=5)},
                                       'first': {101: ExtStanding(rank=1), 102: ExtStanding(rank=9)}})
    mcp_app.provider.team_events[(101, 2026)] = [
        ExtEvent(key=EVENT_KEY, name='Test Qualifier'),
        ExtEvent(key='later', name='Later Meet', start_date=date(2026, 11, 20)),
        ExtEvent(key='first', name='First Meet', start_date=date(2026, 11, 6))]
    call('save_pit_report', event_id=1, team_number=101, answers={'drivetrain': 'swerve'})
    for team, made in ((101, 4), (102, 3), (103, 5)):
        call('save_match_report', event_id=1, match_number=1, team_number=team,
             answers={'teleop_cell_made': made})

    match, failed = call('get_match', event_id=1, match_number=1)
    assert not failed
    assert (match['match'], match['played'], match['starts_in_minutes']) == (1, False, 0)
    assert match['red']['totals']['teleop_cells'] == 7
    assert match['blue']['totals']['teleop_cells'] == 5
    home, partner = match['red']['teams']
    assert (home['number'], home['rank']) == (101, 2)
    assert home['season_events'] == [                   # each rank with the size of the field it was in
        {'name': 'First Meet', 'date': '2026-11-06', 'rank': 1, 'teams': 2},
        {'name': 'Later Meet', 'date': '2026-11-20', 'rank': 5, 'teams': 1}]
    assert 'Swerve' in home['pit_report']['summary']
    assert home['stats']['values']['teleop_cells'] == 4
    assert (partner['rank'], partner['season_events'], partner['pit_report']) == (None, [], None)
    assert match['blue']['teams'][1]['stats'] == {'matches_scouted': 0}
    assert 'unreliable' not in home['stats'] and 'problems' not in home['stats']   # nothing to say

    assert call('get_match', event_id=1, match_number=9) == ('Test Qualifier has no match 9', True)


def test_rankings_best_first_with_history_on_request(mcp_app, call):
    first = ExtEvent(key='first', name='First Meet', start_date=date(2026, 11, 6))
    champs = ExtEvent(key='champs', name='Championship', start_date=date(2026, 12, 10))
    mcp_app.provider.rankings[EVENT_KEY] = {103: 1, 101: 2}
    mcp_app.provider.standings['first'] = {103: ExtStanding(rank=1), 101: ExtStanding(rank=4)}
    mcp_app.provider.team_events.update({(103, 2026): [first], (101, 2026): [first, champs]})

    plain, _ = call('get_event_rankings', event_id=1)
    assert plain == {'columns': ['rank', 'number', 'name'],
                     'rows': [[1, 103, 'Team 103'], [2, 101, 'Team 101'],
                              [None, 102, 'Team 102'], [None, 104, 'Team 104']]}
    assert 'get_team_events' not in mcp_app.provider.calls

    full, _ = call('get_event_rankings', event_id=1, with_history=True)
    assert full['rows'] == plain['rows']
    assert full['other_events'] == [
        {'name': 'First Meet', 'date': '2026-11-06', 'teams': 2, 'ranks': {'101': 4, '103': 1}},
        {'name': 'Championship', 'date': '2026-12-10', 'ranks': {'101': None}}]
    # One read of an event's standings however many of the teams were there
    assert mcp_app.provider.calls.count('get_event_standings') == 2     # First Meet, Championship
    assert 'get_event_ratings' not in mcp_app.provider.calls            # ranks need no ratings

    team, _ = call('get_team', event_id=1, team_number=103)
    assert (team['rank'], team['season_events'][0]['name']) == (1, 'First Meet')


def test_field_strength_is_every_teams_season_in_one_table(mcp_app, call):
    first = ExtEvent(key='first', name='First Meet', start_date=date(2026, 11, 6))
    here = ExtEvent(key=EVENT_KEY, name='Test Qualifier', start_date=date(2026, 12, 4))
    champs = ExtEvent(key='champs', name='Championship', start_date=date(2026, 12, 10))
    mcp_app.provider.team_events.update({(101, 2026): [here, first, champs], (103, 2026): [first]})
    mcp_app.provider.standings.update({
        'first': {101: ExtStanding(rank=4, wins=3, losses=2, ties=0, played=5, ranking_points=2.6,
                                   avg_score=61.4, extras={'Avg Auto': 20.0}),
                  103: ExtStanding(rank=1, wins=5, losses=0, ties=0, played=5, ranking_points=4.8,
                                   avg_score=120.4, extras={'Avg Auto': 31.0}),
                  555: ExtStanding(rank=2)},
        EVENT_KEY: {101: ExtStanding(rank=2, wins=4, losses=1, ties=0)}})
    mcp_app.provider.ratings['first'] = {103: ExtRating(total=71.26, auto=18.0, teleop=53.26)}

    strength, failed = call('get_field_strength', event_id=1)
    assert not failed
    assert strength['events'] == [{'name': 'First Meet', 'date': '2026-11-06', 'teams': 3},
                                  {'name': 'Test Qualifier', 'date': '2026-12-04', 'teams': 1, 'here': True}]
    assert strength['columns'] == ['number', 'event', 'rank', 'record', 'ranking_points', 'avg_score',
                                   'Avg Auto', 'opr', 'opr_auto', 'opr_teleop']
    assert strength['rows'] == [
        [101, 0, 4, '3-2-0', 2.6, 61.4, 20.0, None, None, None],
        [101, 1, 2, '4-1-0', None, None, None, None, None, None],
        [103, 0, 1, '5-0-0', 4.8, 120.4, 31.0, 71.3, 18.0, 53.3]]
    assert strength['names']['103'] == 'Team 103'
    assert strength['no_results'] == [102, 104]         # the Championship has not been played: no row
    assert mcp_app.provider.calls.count('get_event_standings') == 3     # once per event, not per team
    assert mcp_app.provider.calls.count('get_event_ratings') == 2       # only where there are results

    some, _ = call('get_field_strength', event_id=1, team_numbers=[103])
    assert [row[0] for row in some['rows']] == [103] and 'no_results' not in some


def test_scouting_priorities_put_the_least_known_teams_we_will_meet_first(mcp_app, call):
    _schedule(mcp_app, (1, [101, 102], [103, 104], True), (2, [102], [103], False),
              (3, [101, 102], [103, 104], False), (4, [102], [104], False))
    call('save_match_report', event_id=1, match_number=1, team_number=103,
         answers={'teleop_cell_made': 5})
    call('save_pit_report', event_id=1, team_number=104, answers={'drivetrain': 'tank'})

    answer, failed = call('get_scouting_priorities', event_id=1)
    assert not failed and answer['team'] == 101
    rows = {t['number']: t for t in answer['teams']}
    assert list(rows) == [102, 104, 103]            # nothing at all, pit only, a match scouted
    assert answer['reports_wanted'] == 2 and answer['other_thin_teams'] == []
    assert (rows[102]['partner_in'], rows[102]['opponent_in']) == ([3], [])
    assert rows[103]['opponent_in'] == [3] and rows[103]['matches_scouted'] == 1
    assert rows[104]['pit_scouted'] and not rows[102]['pit_scouted']
    # Match 2 is the chance to watch 102 and 103 before we meet them; match 4 is too late
    assert [w['match'] for w in rows[102]['can_watch_in']] == [2]
    assert rows[102]['can_watch_in'][0]['starts_in_minutes'] == 60
    assert rows[104]['can_watch_in'] == []


# --- Writing ---

def test_pit_report_changes_only_what_is_given(call):
    saved, failed = call('save_pit_report', event_id=1, team_number=101,
                         answers={'drivetrain': 'swerve', 'flower_top': True, 'aiming': ['odometry']})
    assert not failed
    call('save_pit_report', event_id=1, team_number=101, answers={'drive_speed': 4, 'flower_top': None})

    data = Robot.query.one().scouting_data
    assert (data['drivetrain'], data['aiming'], data['drive_speed']) == ('swerve', ['odometry'], 4)
    assert data['flower_top'] is None
    team, _ = call('get_team', event_id=1, team_number=101)
    assert team['pit_report']['answers'] == data
    assert 'Swerve' in team['pit_report']['summary']


@pytest.mark.parametrize('answers, complaint', [
    ({'drivetrain': 'hovercraft'}, 'Expected one of: swerve, mecanum, tank, other.'),
    ({'aiming': ['odometry', 'luck']}, 'Expected a list from:'),
    ({'flower_top': 'yes'}, 'Expected true or false.'),
    ({'drive_speed': 9}, 'Expected a whole number from 1 to 5.'),
    ({'auto_tips': 12}, 'Expected a whole number from 0 to 9.'),
    ({'auto_tips': 2.5}, 'Expected a whole number from 0 to 9.'),
    ({'wheels': 4}, 'No such field: wheels.'),
    ({}, 'at least one field'),
])
def test_answers_a_form_would_not_take_are_refused(call, answers, complaint):
    text, failed = call('save_pit_report', event_id=1, team_number=101, answers=answers)
    assert failed and complaint in text
    assert Robot.query.count() == 0


def test_match_report_is_saved_as_the_mentor(call):
    saved, failed = call('save_match_report', event_id=1, match_number=1, team_number=103,
                         answers={'teleop_cell_made': 6, 'auton_leave': True})
    assert not failed and saved['scout'] == 'Mentor'
    call('save_match_report', event_id=1, match_number=1, team_number=103,
         answers={'teleop_cell_missed': 2})

    outcome = Outcome.query.one()                       # updated, not added to
    assert outcome.user.username == 'Mentor'
    assert (outcome.scouting_data['teleop_cell_made'], outcome.scouting_data['teleop_cell_missed']) == (6, 2)


def test_match_report_leaves_other_scouts_reports_alone(call):
    scout, match, team = User.query.filter_by(username='Scout').one(), Match.query.one(), \
        Team.query.filter_by(number=103).one()
    db.session.add(Outcome(match_id=match.id, team_id=team.id, user_id=scout.id,
                           scouting_data={'teleop_cell_made': 1}))
    db.session.commit()

    call('save_match_report', event_id=1, match_number=1, team_number=103,
         answers={'teleop_cell_made': 6})
    by_scout = {o.user.username: o.scouting_data['teleop_cell_made'] for o in Outcome.query}
    assert by_scout == {'Scout': 1, 'Mentor': 6}

    team_view, _ = call('get_team', event_id=1, team_number=103)
    assert {r['scout'] for r in team_view['match_reports']} == {'Scout', 'Mentor'}
    assert team_view['stats']['matches_scouted'] == 1


def test_match_report_needs_a_robot_in_that_match(call):
    assert call('save_match_report', event_id=1, match_number=7, team_number=103,
                answers={'teleop_cell_made': 1}) == ('Test Qualifier has no match 7', True)
    assert call('save_match_report', event_id=1, match_number=1, team_number=999,
                answers={'teleop_cell_made': 1}) == ('Team 999 is not in match 1', True)
    assert Outcome.query.count() == 0


def test_event_stats_cover_every_team(call):
    call('save_match_report', event_id=1, match_number=1, team_number=101,
         answers={'teleop_cell_made': 4})
    stats, _ = call('get_event_stats', event_id=1)
    assert stats['columns'][:3] == ['number', 'name', 'matches_scouted']
    (row,) = stats['rows']                              # one row per scouted team
    assert dict(zip(stats['columns'], row))['teleop_cells'] == 4
    assert row[:3] == [101, 'Team 101', 1]
    assert stats['not_scouted'] == [[102, 'Team 102'], [103, 'Team 103'], [104, 'Team 104']]
    assert stats['metrics']['teleop_cells'] == 'Teleop CELLs'
    assert 'unreliable' not in stats and 'problems' not in stats    # nothing to say, so not said


def test_event_stats_name_the_teams_with_problems(call):
    call('save_match_report', event_id=1, match_number=1, team_number=101,
         answers={'teleop_cell_made': 4, 'problems': ['died']})
    stats, _ = call('get_event_stats', event_id=1)
    assert stats['unreliable'] == [101]
    assert stats['problems'] == {'101': {'Stopped working': 1}}
    team, _ = call('get_team', event_id=1, team_number=101)
    assert team['stats']['unreliable'] and team['stats']['problems'] == {'Stopped working': 1}
