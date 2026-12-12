# Security tactic "detect intrusion" (server/services/user_management/service.py): too many failed logins for one
# username raise one IntrusionSuspected warning. A fake clock moves time forward; no real waiting.
from server.events.event_bus import EventBus
from server.events.event_types import INTRUSION_SUSPECTED
from server.services.user_management.service import UserService
from tests.adapters.users import UserRepository


class Clock:
    def __init__(self): self.now = 1_000_000.0
    def __call__(self): return self.now


class SpyBus:
    def __init__(self): self.events = []
    def publish(self, name, data): self.events.append((name, data))


def service(tmp_path, bus=None):
    clock = Clock()
    users = UserService(UserRepository(tmp_path / 'users.json'), bus=bus, failed_limit=5, failed_window=600, clock=clock)
    users.create('operator1', 'right-password-1', 'operator')
    return users, clock


def fail(users, clock, times, username='operator1', step=10):
    for _ in range(times):
        assert users.login(username, 'wrong-password') is None
        clock.now += step


def test_fifth_failed_login_raises_one_warning(tmp_path):
    bus = SpyBus()
    users, clock = service(tmp_path, bus)
    fail(users, clock, 4)
    assert users.security_warnings() == [] and bus.events == []
    fail(users, clock, 1)
    [warning] = users.security_warnings()
    assert warning['username'] == 'operator1' and warning['failed_logins'] == 5 and warning['window_minutes'] == 10
    assert bus.events == [(INTRUSION_SUSPECTED, warning)]
    fail(users, clock, 1)                      # the count starts again: no new warning for the 6th failure
    assert len(users.security_warnings()) == 1 and len(bus.events) == 1


def test_old_failures_do_not_count(tmp_path):
    users, clock = service(tmp_path)
    fail(users, clock, 4, step=200)            # 4 failures spread over 13 minutes
    fail(users, clock, 1)                      # only 3 of the 5 are inside the last 10 minutes
    assert users.security_warnings() == []


def test_unknown_usernames_are_counted_too(tmp_path):
    users, clock = service(tmp_path)
    fail(users, clock, 5, username='guess-admin')
    assert [w['username'] for w in users.security_warnings()] == ['guess-admin']


def test_correct_login_still_works_and_raises_nothing(tmp_path):
    users, clock = service(tmp_path)
    assert users.login('operator1', 'right-password-1')['user']['username'] == 'operator1'
    assert users.security_warnings() == []


def test_warning_reaches_subscribers_through_the_real_event_bus(tmp_path):
    bus, received = EventBus(), []
    bus.subscribe(INTRUSION_SUSPECTED, received.append)
    try:
        users, clock = service(tmp_path, bus)
        fail(users, clock, 5)
        bus.drain()
    finally:
        bus.close()
    assert [e['username'] for e in received] == ['operator1']
