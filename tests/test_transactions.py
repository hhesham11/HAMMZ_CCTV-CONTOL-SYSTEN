# Availability tactic "transactions" (server/database.py): one `with connection()` block is one transaction:
# everything is committed together, or on any error everything is rolled back. A fake MySQL driver is used,
# so no database is needed. The last test checks that connection() really uses the retry tactic.
import sys
import types
import pytest
import server.database as database


class FakeCursor:
    def __init__(self, db): self.db = db
    def execute(self, sql, params=None): self.db.log.append(sql)
    def close(self): self.db.log.append('cursor closed')


class FakeDb:
    def __init__(self): self.log = []
    def cursor(self, dictionary=False): return FakeCursor(self)
    def commit(self): self.log.append('COMMIT')
    def rollback(self): self.log.append('ROLLBACK')
    def close(self): self.log.append('connection closed')


@pytest.fixture
def fake_mysql(monkeypatch):
    db, state = FakeDb(), {'fail_first': 0, 'calls': 0}
    def connect(**settings):
        state['calls'] += 1
        if state['calls'] <= state['fail_first']:
            error = Exception('cannot connect to MySQL'); error.errno = 2003
            raise error
        return db
    connector = types.SimpleNamespace(connect=connect)
    package = types.ModuleType('mysql'); package.connector = connector
    monkeypatch.setitem(sys.modules, 'mysql', package)
    monkeypatch.setitem(sys.modules, 'mysql.connector', connector)
    monkeypatch.setenv('CAMPUS_DB_PASSWORD', 'test-only')
    return db, state


def test_success_is_committed(fake_mysql):
    db, _ = fake_mysql
    with database.connection() as cursor:
        cursor.execute('INSERT INTO evidence_clips VALUES (1)')
        cursor.execute('INSERT INTO evidence_clip_chunks VALUES (1, 0)')
    assert db.log.index('COMMIT') > db.log.index('INSERT INTO evidence_clip_chunks VALUES (1, 0)')
    assert 'ROLLBACK' not in db.log
    assert db.log[-2:] == ['cursor closed', 'connection closed']


def test_error_rolls_back_everything(fake_mysql):
    db, _ = fake_mysql
    with pytest.raises(RuntimeError):
        with database.connection() as cursor:
            cursor.execute('INSERT INTO evidence_clips VALUES (1)')
            raise RuntimeError('crash in the middle of saving')
    assert 'ROLLBACK' in db.log and 'COMMIT' not in db.log   # the half-saved clip is undone
    assert db.log[-2:] == ['cursor closed', 'connection closed']


def test_connection_retries_when_the_database_is_not_ready(fake_mysql):
    db, state = fake_mysql
    state['fail_first'] = 1                                   # MySQL is not ready on the first try
    with database.connection() as cursor:
        cursor.execute('SELECT 1')
    assert state['calls'] == 2 and 'COMMIT' in db.log
