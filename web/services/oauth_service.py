"""ScoutPro as a small OAuth 2.1 server, for Claude (or ChatGPT) connecting to /mcp.

Claude registers itself, sends the mentor here to sign in, and gets a token it
sends with every /mcp call. Who the mentor is comes from Google; whether they
may come in is `User.email`.

Nothing is stored: client ids, codes and tokens are values signed with
SECRET_KEY, each kind under its own salt so one can't pass for another.
Access is taken away by clearing the user's email, which every call checks.
"""
import base64
import hashlib
import hmac
import time
from urllib.parse import urlencode, urlsplit

import requests
from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from web.extensions import db
from web.models.user import User

SCOPE = 'scoutpro'
CODE_SECONDS = 60
LOGIN_SECONDS = 600                     # from our authorize page to Google and back
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 60 * 60 * 24 * 30

# Where a signed-in mentor may be sent back to: Claude's or ChatGPT's apps, or a program
# on their own machine (Claude Code). Anywhere else could be a page collecting tokens.
REDIRECT_HOSTS = {'claude.ai', 'claude.com', 'chatgpt.com'}
LOOPBACK_HOSTS = {'localhost', '127.0.0.1', '::1'}

GOOGLE_AUTHORIZE_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GOOGLE_USERINFO_URL = 'https://openidconnect.googleapis.com/v1/userinfo'
GOOGLE_TIMEOUT = 10

_used_codes = {}                        # code -> when it stops mattering (one server process)


class OAuthError(Exception):
    """A refusal, in the words OAuth gives it (`invalid_grant`, ...)."""

    def __init__(self, error, description=''):
        super().__init__(description or error)
        self.error = error
        self.description = description


def _signer(salt):
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt=f'oauth-{salt}')


def _sign(salt, data):
    return _signer(salt).dumps(data)


def _read(salt, value, max_age=None):
    """The data in a signed value, or None if it is forged, damaged or too old."""
    try:
        return _signer(salt).loads(value or '', max_age=max_age)
    except BadData:
        return None


class OAuthService:

    # --- Clients (Claude registering itself) ---

    @staticmethod
    def allowed_redirect(uri):
        parts = urlsplit(uri or '')
        if parts.scheme == 'https':
            return parts.hostname in REDIRECT_HOSTS
        return parts.scheme == 'http' and parts.hostname in LOOPBACK_HOSTS

    @staticmethod
    def register_client(redirect_uris, name=None):
        if not redirect_uris or not isinstance(redirect_uris, list) \
                or not all(isinstance(u, str) and OAuthService.allowed_redirect(u) for u in redirect_uris):
            raise OAuthError('invalid_redirect_uri',
                             'redirect_uris must be on claude.ai, claude.com, chatgpt.com or this computer')
        return _sign('client', {'redirect_uris': redirect_uris, 'name': str(name or '')[:80]})

    @staticmethod
    def check_client(client_id, redirect_uri):
        """The client's registration if `redirect_uri` is one of its own."""
        client = _read('client', client_id)
        if not client or not _same_redirect(redirect_uri, client['redirect_uris']):
            raise OAuthError('invalid_request', 'Unknown client or redirect address')
        return client

    # --- Sign-in (through Google) ---

    @staticmethod
    def google_configured():
        config = current_app.config
        return bool(config.get('GOOGLE_CLIENT_ID') and config.get('GOOGLE_CLIENT_SECRET'))

    @staticmethod
    def google_login_url(request_args, callback_url):
        """Google's sign-in page, carrying Claude's request so the callback can finish it."""
        state = _sign('login', {k: request_args.get(k, '') for k in
                                ('client_id', 'redirect_uri', 'code_challenge', 'state', 'resource')})
        return GOOGLE_AUTHORIZE_URL + '?' + urlencode({
            'client_id': current_app.config['GOOGLE_CLIENT_ID'],
            'redirect_uri': callback_url,
            'response_type': 'code',
            'scope': 'openid email',
            'state': state,
            'prompt': 'select_account',
        })

    @staticmethod
    def read_login(state):
        return _read('login', state, max_age=LOGIN_SECONDS)

    @staticmethod
    def google_email(code, callback_url):
        """The verified email of whoever just signed in with Google, or None."""
        config = current_app.config
        try:
            token = requests.post(GOOGLE_TOKEN_URL, timeout=GOOGLE_TIMEOUT, data={
                'code': code,
                'client_id': config['GOOGLE_CLIENT_ID'],
                'client_secret': config['GOOGLE_CLIENT_SECRET'],
                'redirect_uri': callback_url,
                'grant_type': 'authorization_code',
            }).json().get('access_token')
            if not token:
                return None
            info = requests.get(GOOGLE_USERINFO_URL, timeout=GOOGLE_TIMEOUT,
                                headers={'Authorization': f'Bearer {token}'}).json()
        except (requests.RequestException, ValueError):
            return None
        return info.get('email') if info.get('email_verified') in (True, 'true') else None

    @staticmethod
    def user_for_email(email):
        email = (email or '').strip().lower()
        return User.query.filter(db.func.lower(User.email) == email).first() if email else None

    # --- Codes and tokens ---

    @staticmethod
    def issue_code(user, login):
        return _sign('code', {'uid': user.id, **{k: login[k] for k in
                                                 ('client_id', 'redirect_uri', 'code_challenge')}})

    @staticmethod
    def redeem_code(code, client_id, redirect_uri, verifier):
        """Tokens for a code Claude was just handed. A code works once."""
        grant = _read('code', code, max_age=CODE_SECONDS)
        if not grant or code in _used_codes:
            raise OAuthError('invalid_grant', 'Code is wrong, used or expired')
        if grant['client_id'] != client_id or grant['redirect_uri'] != redirect_uri:
            raise OAuthError('invalid_grant', 'Code was issued to another client')
        if not _pkce_matches(verifier, grant['code_challenge']):
            raise OAuthError('invalid_grant', 'code_verifier does not match')
        _remember_used(code)
        return OAuthService._tokens(grant['uid'], client_id)

    @staticmethod
    def refresh(refresh_token, client_id):
        grant = _read('refresh', refresh_token, max_age=REFRESH_SECONDS)
        if not grant or grant['client_id'] != client_id or not _allowed_user(grant['uid']):
            raise OAuthError('invalid_grant', 'Refresh token is wrong or expired')
        return OAuthService._tokens(grant['uid'], client_id)

    @staticmethod
    def _tokens(user_id, client_id):
        return {
            'access_token': _sign('access', {'uid': user_id}),
            'token_type': 'Bearer',
            'expires_in': ACCESS_SECONDS,
            'refresh_token': _sign('refresh', {'uid': user_id, 'client_id': client_id}),
            'scope': SCOPE,
        }

    @staticmethod
    def user_for_token(access_token):
        """The user a /mcp call is made as, or None. Asked on every call, so a
        user whose email is cleared is out at once."""
        grant = _read('access', access_token, max_age=ACCESS_SECONDS)
        return _allowed_user(grant['uid']) if grant else None


def _allowed_user(user_id):
    user = db.session.get(User, user_id)
    return user if user and user.email else None


def _same_redirect(uri, registered):
    """Exact match, except that a program on this computer may pick its port."""
    if uri in registered:
        return True
    parts = urlsplit(uri or '')
    if parts.scheme != 'http' or parts.hostname not in LOOPBACK_HOSTS:
        return False
    return any((r.scheme, r.hostname, r.path) == (parts.scheme, parts.hostname, parts.path)
               for r in map(urlsplit, registered))


def _pkce_matches(verifier, challenge):
    if not verifier or not challenge:
        return False
    digest = hashlib.sha256(verifier.encode('ascii', 'ignore')).digest()
    return hmac.compare_digest(base64.urlsafe_b64encode(digest).rstrip(b'=').decode(), challenge)


def _remember_used(code):
    now = time.time()
    for old in [c for c, until in _used_codes.items() if until < now]:
        del _used_codes[old]
    _used_codes[code] = now + CODE_SECONDS
