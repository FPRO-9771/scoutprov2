"""SQLite kept across restarts: restore on startup, save after each change."""
import sqlite3

import pytest
from flask import g

from web import create_app, db_backup
from web.extensions import db as _db
from web.models import Event, Game, Team, User


@pytest.fixture(autouse=True)
def fresh_state():
    db_backup._last_saved = None
    yield
    db_backup._last_saved = None


def _rows(path):
    with sqlite3.connect(path) as conn:
        return [r[0] for r in conn.execute('select name from t order by name')]


def _make(path, *names):
    with sqlite3.connect(path) as conn:
        conn.execute('create table if not exists t (name text)')
        conn.executemany('insert into t values (?)', [(n,) for n in names])


def test_local_path():
    assert db_backup.local_path('sqlite:////tmp/scoutpro.db') == '/tmp/scoutpro.db'
    assert db_backup.local_path('sqlite://') is None
    assert db_backup.local_path('postgresql+psycopg2://u:p@host/db') is None


def test_save_then_restore_round_trip(tmp_path):
    storage = tmp_path / 'bucket'
    storage.mkdir()
    local, saved = str(tmp_path / 'live.db'), str(storage / 'scoutpro.db')

    assert db_backup.restore(local, saved) is False         # nothing saved yet
    _make(local, 'a')
    assert db_backup.save(local, saved) is True
    assert db_backup.save(local, saved) is False            # unchanged: no second copy
    _make(local, 'b')
    assert db_backup.save(local, saved) is True

    restored = str(tmp_path / 'after-restart.db')
    assert db_backup.restore(restored, saved) is True
    assert _rows(restored) == ['a', 'b']
    assert db_backup.save(restored, saved) is False         # a restart alone saves nothing


def test_unmounted_storage_stops_startup(tmp_path):
    """Never start empty and later overwrite the real database."""
    local, saved = str(tmp_path / 'live.db'), str(tmp_path / 'not-mounted' / 'scoutpro.db')
    with pytest.raises(RuntimeError, match='not available'):
        db_backup.restore(local, saved)
    _make(local, 'a')
    with pytest.raises(RuntimeError, match='not available'):
        db_backup.save(local, saved)


@pytest.fixture
def saved_app(tmp_path):
    storage = tmp_path / 'bucket'
    storage.mkdir()

    class SavedConfig:
        TESTING = True
        SECRET_KEY = 'test'
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'live.db'}"
        DB_SAVE_PATH = str(storage / 'scoutpro.db')

    app = create_app(SavedConfig)
    with app.app_context():
        _db.create_all()
        team = Team(league='frc', number=9771, name='FPRO', is_home=True)
        game = Game(name='Rebuilt', league='frc', score_config=[])
        _db.session.add_all([team, game])
        _db.session.commit()
        _db.session.add(Event(game_id=game.id, name='Traverse City'))
        _db.session.commit()
        g.pop('db_changed', None)    # set-up shares this app context with the requests below
        yield app, storage / 'scoutpro.db', team.id
        _db.session.remove()
        _db.drop_all()


def test_request_that_writes_is_saved_before_it_returns(saved_app):
    app, saved, team_id = saved_app
    client = app.test_client()
    assert not saved.exists()                                # set-up ran outside a request

    client.get(f'/login?team={team_id}')
    assert not saved.exists()                                # reading saves nothing

    client.post('/login', data={'username': 'new scout'})
    with sqlite3.connect(saved) as conn:
        assert conn.execute('select username from users').fetchall() == [('new scout',)]

    before = saved.stat().st_mtime_ns
    client.get('/events')
    assert saved.stat().st_mtime_ns == before                # still nothing to save


def test_failed_save_does_not_fail_the_request(saved_app, monkeypatch):
    app, saved, team_id = saved_app
    client = app.test_client()
    client.get(f'/login?team={team_id}')

    def broken(local, saved):
        raise OSError('bucket unavailable')
    monkeypatch.setattr(db_backup, 'save', broken)
    assert client.post('/login', data={'username': 'scout'}).status_code == 302
    assert User.query.filter_by(username='scout').count() == 1
