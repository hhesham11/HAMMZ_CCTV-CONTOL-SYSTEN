# Security tactics in User Management (server/services/user_management/service.py):
# "authenticate actors": only the right password gives a session token; a made-up or expired token is refused.
# "revoke access": logout, a password reset and disabling an account end that user's sessions at once.
import server.services.user_management.service as user_service
from server.services.user_management.service import UserService
from tests.adapters.users import UserRepository


def make(tmp_path):
    users = UserService(UserRepository(tmp_path / 'users.json'))
    users.create('admin', 'admin-password-1', 'administrator')
    users.create('operator1', 'operator-pass-1', 'operator')
    return users


def test_login_needs_the_right_password(tmp_path):
    users = make(tmp_path)
    assert users.login('operator1', 'wrong-password') is None
    assert users.login('nobody', 'operator-pass-1') is None
    session = users.login('operator1', 'operator-pass-1')
    assert session['user'] == {'username': 'operator1', 'role': 'operator', 'active': True}   # no password hash sent
    assert users.current(session['token'])['username'] == 'operator1'


def test_made_up_or_expired_token_is_refused(tmp_path, monkeypatch):
    users = make(tmp_path)
    token = users.login('operator1', 'operator-pass-1')['token']
    assert users.current('made-up-token') is None
    one_hour_later = user_service.time() + 3601
    monkeypatch.setattr(user_service, 'time', lambda: one_hour_later)
    assert users.current(token) is None                     # a login lasts 1 hour


def test_logout_ends_the_session(tmp_path):
    users = make(tmp_path)
    token = users.login('operator1', 'operator-pass-1')['token']
    users.logout(token)
    assert users.current(token) is None


def test_password_reset_and_disabling_end_all_sessions(tmp_path):
    users = make(tmp_path)
    first = users.login('operator1', 'operator-pass-1')['token']
    second = users.login('operator1', 'operator-pass-1')['token']   # for example a second browser
    admin = users.login('admin', 'admin-password-1')['token']
    users.reset_password('operator1', 'new-password-12')
    assert users.current(first) is None and users.current(second) is None
    assert users.current(admin)['username'] == 'admin'                # other users stay logged in
    token = users.login('operator1', 'new-password-12')['token']
    users.update('operator1', 'operator', False)                      # the administrator disables the account
    assert users.current(token) is None
    assert users.login('operator1', 'new-password-12') is None        # and it cannot log in again
