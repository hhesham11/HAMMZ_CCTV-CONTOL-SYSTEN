# Availability tactic "retry" (server/database.py): a failed database connection is tried again with a growing
# wait; errors that trying again cannot fix are raised at once. No MySQL is needed: connect is a fake function.
import pytest
from server.database import connect_with_retry, is_temporary


class DbError(Exception):
    """Stands in for a mysql.connector error, which carries the MySQL error number in .errno."""
    def __init__(self, errno): super().__init__(f'MySQL error {errno}'); self.errno = errno


def flaky(failures, errno=2003):
    """A fake connect() that fails `failures` times with `errno`, then returns 'connection'."""
    calls = []
    def connect():
        calls.append(1)
        if len(calls) <= failures: raise DbError(errno)
        return 'connection'
    return connect, calls


def test_connection_succeeds_after_temporary_failures():
    connect, calls = flaky(2)
    waits = []
    assert connect_with_retry(connect, attempts=5, first_delay=0.5, sleep=waits.append) == 'connection'
    assert len(calls) == 3
    assert waits == [0.5, 1.0]          # each wait is double the one before


def test_gives_up_after_the_last_attempt():
    connect, calls = flaky(10)
    waits = []
    with pytest.raises(DbError):
        connect_with_retry(connect, attempts=5, first_delay=0.5, sleep=waits.append)
    assert len(calls) == 5
    assert waits == [0.5, 1.0, 2.0, 4.0]


def test_wrong_password_is_not_retried():
    connect, calls = flaky(10, errno=1045)  # 1045 = access denied: trying again cannot help
    waits = []
    with pytest.raises(DbError):
        connect_with_retry(connect, attempts=5, sleep=waits.append)
    assert len(calls) == 1 and waits == []


def test_only_connection_problems_count_as_temporary():
    assert all(is_temporary(DbError(n)) for n in (2003, 2005, 2006, 2013))   # cannot connect, unknown host, gone away, lost
    assert not any(is_temporary(DbError(n)) for n in (1045, 1049, 1064))     # wrong password, unknown database, SQL error
    assert not is_temporary(ValueError('not a database error'))
