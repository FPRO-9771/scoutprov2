import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key')
    FLASK_ENV = os.environ.get('FLASK_ENV', 'development')

    # Database — some hosts hand out postgres://. Name the driver explicitly: SQLAlchemy 2.1
    # defaults postgresql:// to psycopg 3, but we ship psycopg2.
    database_url = os.environ.get('DATABASE_URL', 'sqlite:///scoutpro.db')
    for prefix in ('postgres://', 'postgresql://'):
        if database_url.startswith(prefix):
            database_url = database_url.replace(prefix, 'postgresql+psycopg2://', 1)
    SQLALCHEMY_DATABASE_URI = database_url

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Where a SQLite database is kept between restarts on a host with no lasting
    # disk (see web/db_backup.py). Unset in dev.
    DB_SAVE_PATH = os.environ.get('DB_SAVE_PATH')

    # The Blue Alliance API
    TBA_API_KEY = os.environ.get('TBA_API_KEY')

    # FIRST's FTC Events API (free: https://ftc-events.firstinspires.org/services/API).
    # Without these, FTC data comes from FTCScout alone.
    FTC_API_USERNAME = os.environ.get('FTC_API_USERNAME')
    FTC_API_TOKEN = os.environ.get('FTC_API_TOKEN')

    # Google sign-in for mentors connecting Claude to ScoutPro (web/mcp, docs/mcp.md).
    # Without these the connector can't be signed in to; the rest of the app is unaffected.
    GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID')
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET')

    # Lead mentors: the Google addresses, comma-separated, whose AI may also say who else
    # can connect (list_users and set_user_email in web/mcp/tools.py). Each still needs
    # that address on their own user.
    LEAD_MENTOR_EMAILS = frozenset(filter(None, (
        e.strip().lower() for e in os.environ.get('LEAD_MENTOR_EMAILS', '').split(','))))

    # Dev-only: treat every match as unplayed so past events render priority UI as if live
    DEV_PRETEND_UNPLAYED = os.environ.get('DEV_PRETEND_UNPLAYED') == '1'

    # Stay signed in (with the chosen event) across browser restarts, and don't
    # re-send the cookie on every response
    PERMANENT_SESSION_LIFETIME = timedelta(days=180)
    SESSION_REFRESH_EACH_REQUEST = False

    # Brotli level for pages and static files: noticeably smaller than the default
    # (4) for a few milliseconds of server time
    COMPRESS_BR_LEVEL = 6

    # Session security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = FLASK_ENV == 'production'
