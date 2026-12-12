"""Small HTTP client shared by the Milestone 3 evaluation scripts.

Standard library only, so nothing has to be installed. It talks to the running backend exactly like the
React dashboard does (REST + bearer token), so every measurement goes through the real system.
Passwords are never stored or printed: the admin password comes from CAMPUS_ADMIN_PASSWORD or is typed.
"""
import getpass
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

BASE = os.getenv('CAMPUS_API', 'http://127.0.0.1:8001')
RESULTS = Path(__file__).resolve().parents[1] / 'outputs' / 'evaluation'


def _decode(raw):
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return raw


def request(method, path, token=None, body=None, files=None, form=None, timeout=900):
    """One HTTP call. Returns (status, json-or-bytes). Raises OSError if the server cannot be reached."""
    headers, data = {}, None
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if files or form:
        boundary = uuid.uuid4().hex
        parts = []
        for name, value in (form or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        for name, (filename, content, ctype) in (files or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                         f'Content-Type: {ctype}\r\n\r\n'.encode() + content + b'\r\n')
        data = b''.join(parts) + f'--{boundary}--\r\n'.encode()
        headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
    elif body is not None:
        data = json.dumps(body).encode()
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, _decode(response.read())
    except urllib.error.HTTPError as error:
        return error.code, _decode(error.read())


def health(timeout=3):
    """True when GET /health answers 'ok' (used to detect crashes and recovery)."""
    try:
        status, body = request('GET', '/health', timeout=timeout)
        return status == 200 and isinstance(body, dict) and body.get('status') == 'ok'
    except OSError:
        return False


def wait_until_healthy(limit=300):
    start = time.monotonic()
    while time.monotonic() - start < limit:
        if health():
            return time.monotonic() - start
        time.sleep(1)
    raise SystemExit(f'The backend at {BASE} did not become healthy within {limit} s. Is the stack running?')


class Session:
    """A logged-in user. Logs in again by itself when the 1-hour session ends or the server restarted."""

    def __init__(self, username, password):
        self.username, self._password = username, password
        self.token = self._login()

    def _login(self):
        status, body = request('POST', '/auth/login', body={'username': self.username, 'password': self._password})
        if status != 200:
            raise PermissionError(f'Login failed for {self.username} (HTTP {status})')
        return body['token']

    def call(self, method, path, **kwargs):
        status, body = request(method, path, token=self.token, **kwargs)
        if status == 401:  # session expired or server restarted (sessions live in memory)
            self.token = self._login()
            status, body = request(method, path, token=self.token, **kwargs)
        return status, body


def admin_session():
    """Administrator session: CAMPUS_ADMIN_USER (default admin) and CAMPUS_ADMIN_PASSWORD, or typed in."""
    user = os.getenv('CAMPUS_ADMIN_USER', 'admin')
    password = os.getenv('CAMPUS_ADMIN_PASSWORD')
    if password:
        try:
            return Session(user, password)
        except PermissionError:
            print('The password in CAMPUS_ADMIN_PASSWORD did not work for this database.')
    return Session(user, getpass.getpass(f'Password for the "{user}" account: '))


def save(name, data, markdown):
    """Write outputs/evaluation/<name>_<time>.json and .md and print the paths."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    json_path, md_path = RESULTS / f'{name}_{stamp}.json', RESULTS / f'{name}_{stamp}.md'
    json_path.write_text(json.dumps(data, indent=2, default=str))
    md_path.write_text(markdown)
    print(f'\nSaved: {md_path.relative_to(RESULTS.parents[1])}\n       {json_path.relative_to(RESULTS.parents[1])}')
    return md_path


def percentile(values, p):
    """Nearest-rank percentile (p in 0..100) of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, -(-p * len(ordered) // 100))  # ceil(p/100 * n)
    return ordered[int(rank) - 1]
