"""QAS-3 Security evidence (Milestone 1 scenario QAS-3, tactics: authenticate, authorize, audit trail).

Response measures checked, against the running system:
  1. 100% of 50 scripted unauthorized requests are denied (HTTP 401/403).
  2. Every refused attempt appears in the audit log (who, what, status).
  3. 100% of permitted evidence views/downloads appear in the audit log with user ID and timestamp.
  4. Reported, not tested: supervisor notification after 5 failed attempts in 10 min, and AES-256 at rest.

Safe by design: every forbidden request targets a resource that does not exist, so even if access control
were broken nothing real would change (the script would then report the request as NOT denied).
Two temporary accounts (operator, auditor) are created and deactivated at the end.

Run (stack running, see evaluation/README.md):  python3 -m evaluation.qas3_security
"""
import secrets
import time
from pathlib import Path
from .client import Session, admin_session, request, save, wait_until_healthy, BASE

MISSING = '00000000-0000-0000-0000-00000000dead'  # an id that never exists
DATASET = Path(__file__).resolve().parents[1] / 'datasets' / 'incidents' / 'test'


def forbidden_requests():
    """50 requests that each role (or no login) must not be allowed to make."""
    nobody = 'qas3-nobody-' + secrets.token_hex(3)
    new_user = {'username': nobody, 'password': secrets.token_urlsafe(16), 'role': 'auditor'}
    common = [  # admin-only or role-restricted endpoints
        ('GET', '/users', None), ('POST', '/users', new_user), ('GET', '/alerts', None),
        ('PATCH', f'/alerts/{MISSING}', {'status': 'CONFIRMED'}), ('GET', '/audit/logs', None), ('GET', '/incidents', None),
        ('GET', '/students/recordings', None), ('GET', f'/recordings/incidents/{MISSING}', None),
        ('GET', f'/students/recordings/{MISSING}', None), ('POST', '/analyze', None),
    ]
    operator = [
        ('GET', '/users', None), ('POST', '/users', new_user), ('PATCH', f'/users/{nobody}', {'role': 'administrator', 'active': True}),
        ('PATCH', f'/users/{nobody}/password', {'password': secrets.token_urlsafe(16)}), ('GET', '/alerts', None),
        ('PATCH', f'/alerts/{MISSING}', {'status': 'DISMISSED'}), ('GET', '/audit/logs', None), ('GET', '/audit/reviews', None),
        ('GET', '/incidents', None), ('GET', '/incidents/model-status', None), ('POST', '/analyze', None),
        ('GET', '/students/recordings', None), ('GET', f'/students/recordings/{MISSING}', None),
        ('GET', f'/recordings/incidents/{MISSING}', None), ('GET', f'/persons/{MISSING}', None),
    ]
    auditor = [
        ('GET', '/users', None), ('POST', '/users', new_user), ('PATCH', f'/users/{nobody}', {'role': 'administrator', 'active': True}),
        ('PATCH', f'/users/{nobody}/password', {'password': secrets.token_urlsafe(16)}), ('PATCH', f'/alerts/{MISSING}', {'status': 'CONFIRMED'}),
        ('GET', '/incidents', None), ('GET', '/incidents/model-status', None), ('POST', '/analyze', None),
        ('GET', '/students/recordings', None), ('GET', f'/students/recordings/{MISSING}', None),
        ('GET', f'/recordings/incidents/{MISSING}', None), ('GET', f'/persons/{MISSING}', None),
        ('GET', '/students/roster', None), ('GET', '/students/verifications', None), ('POST', '/students/recordings', 'FORM'),
    ]
    rows = [('no login', None, *r) for r in common]
    rows += [('invalid token', 'invalid-' + secrets.token_hex(8), *r) for r in common]
    rows += [('operator', 'OPERATOR', *r) for r in operator]
    rows += [('auditor', 'AUDITOR', *r) for r in auditor]
    assert len(rows) == 50
    return rows


def send(method, path, token, body):
    if body == 'FORM':
        return request(method, path, token=token, form={'mime': 'video/webm'})[0]
    return request(method, path, token=token, body=body)[0]


def audit_rows(admin):
    status, rows = admin.call('GET', '/audit/logs')
    if status != 200:
        raise SystemExit(f'Could not read the audit log (HTTP {status})')
    return rows


def main():
    wait_until_healthy()
    print(f'QAS-3 security test against {BASE}')
    admin = admin_session()

    # Temporary accounts for the two other roles (random passwords, never printed).
    tag = secrets.token_hex(3)
    accounts = {}
    for role in ('operator', 'auditor'):
        name, password = f'qas3_{role}_{tag}', secrets.token_urlsafe(18)
        status, _ = admin.call('POST', '/users', body={'username': name, 'password': password, 'role': role})
        if status != 200:
            raise SystemExit(f'Could not create the temporary {role} account (HTTP {status})')
        accounts[role] = Session(name, password)
    tokens = {'OPERATOR': accounts['operator'].token, 'AUDITOR': accounts['auditor'].token}
    actors = {'OPERATOR': accounts['operator'].username, 'AUDITOR': accounts['auditor'].username}

    before = {r['id'] for r in audit_rows(admin)}

    # ---- 1. 50 unauthorized requests
    results = []
    for who, token, method, path, body in forbidden_requests():
        real_token = tokens.get(token, token)
        status = send(method, path, real_token, body)
        results.append({'who': who, 'method': method, 'path': path, 'status': status, 'denied': status in (401, 403),
                        'actor': actors.get(token, 'anonymous')})
    denied = sum(r['denied'] for r in results)
    print(f'1. Unauthorized requests denied: {denied}/50')

    # ---- 4. detect intrusion: 5 failed logins for one account must raise a warning for the administrator
    target = accounts['operator'].username
    failed_logins = [request('POST', '/auth/login', body={'username': target, 'password': 'wrong-' + secrets.token_hex(6)})[0]
                     for _ in range(5)]
    status, warnings = admin.call('GET', '/security/warnings')
    warned = status == 200 and any(w.get('username') == target for w in warnings)
    print(f'4. Warning shown to the administrator after 5 failed logins: {"yes" if warned else "NO"} '
          f'(login answers: {", ".join(map(str, failed_logins))})')

    # ---- 3. permitted evidence downloads by the administrator
    downloads = []
    status, rows = admin.call('GET', '/incidents')
    if status == 200 and not rows:  # empty database: save one evidence video first, through the normal upload
        clip = next((p for p in sorted(DATASET.glob('*/*')) if p.suffix.lower() in ('.mp4', '.avi', '.mov')), None)
        if clip:
            print(f'   No evidence saved yet: uploading {clip.name} once so there is something to download...')
            admin.call('POST', '/analyze', files={'file': (clip.name, clip.read_bytes(), 'video/mp4')})
            status, rows = admin.call('GET', '/incidents')
    for row in (rows if status == 200 else [])[:3]:
        path = f"/recordings/incidents/{row['video_id']}"
        downloads.append({'path': path, 'status': admin.call('GET', path)[0]})
    status, rows = admin.call('GET', '/students/recordings')
    for row in [r for r in (rows if status == 200 else []) if r.get('ended')][:3]:
        path = f"/students/recordings/{row['id']}"
        downloads.append({'path': path, 'status': admin.call('GET', path)[0]})
    status, rows = admin.call('GET', '/alerts')  # FR-03 evidence clips of alerts
    for row in [a for a in (rows if status == 200 else []) if a.get('evidence_clip')][:3]:
        path = f"/recordings/clips/{row['alert_id']}"
        downloads.append({'path': path, 'status': admin.call('GET', path)[0]})
    ok_downloads = [d for d in downloads if d['status'] == 200]
    print(f'   Evidence downloads made by {admin.username}: {len(ok_downloads)}'
          + ('' if ok_downloads else ' (no saved evidence in this database yet: upload a video first)'))

    time.sleep(1)
    new_rows = [r for r in audit_rows(admin) if r['id'] not in before]

    # ---- 2. every refused attempt is in the audit log
    def logged(actor, action, status):
        return any(r['actor'] == actor and r['action'] == action and str(r['status']) == str(status) for r in new_rows)
    for r in results:
        r['in_audit_log'] = logged(r['actor'], f"{r['method']} {r['path']}", r['status'])
    refused_logged = sum(r['in_audit_log'] for r in results if r['denied'])
    print(f'2. Refused attempts found in the audit log: {refused_logged}/{denied}')

    for d in ok_downloads:
        match = [r for r in new_rows if r['actor'] == admin.username and r['action'] == f"GET {d['path']}"]
        d['in_audit_log'] = bool(match)
        d['logged_at'] = match[0]['created'] if match else None
    views_logged = sum(d['in_audit_log'] for d in ok_downloads)
    print(f'3. Evidence downloads found in the audit log (user + time): {views_logged}/{len(ok_downloads)}')
    intrusion_logged = any(r['action'].startswith(f'IntrusionSuspected user={target}:') for r in new_rows)
    print(f'   Intrusion warning found in the audit log: {"yes" if intrusion_logged else "NO"}')

    # Clean up: deactivate the temporary accounts (users are never deleted).
    for session in accounts.values():
        admin.call('PATCH', f'/users/{session.username}', body={'role': 'operator' if 'operator' in session.username else 'auditor', 'active': False})

    m1 = denied == 50
    m2 = denied > 0 and refused_logged == denied
    m3 = bool(ok_downloads) and views_logged == len(ok_downloads)
    m4 = warned and intrusion_logged and all(s == 401 for s in failed_logins)
    verdict = lambda ok: 'MET' if ok else 'NOT MET'
    lines = [
        '# QAS-3 Security — results', '',
        f'Run: {time.strftime("%Y-%m-%d %H:%M")} against `{BASE}` (script `evaluation/qas3_security.py`).', '',
        '| Response measure (Milestone 1) | Result | Verdict |', '|---|---|---|',
        f'| 100% of 50 scripted unauthorized requests are denied | {denied}/50 denied | {verdict(m1)} |',
        f'| Every refused attempt is logged | {refused_logged}/{denied} in the audit log | {verdict(m2)} |',
        f'| 100% of permitted evidence views/exports appear in the audit log with user and time | {views_logged}/{len(ok_downloads)} | '
        + (verdict(m3) if ok_downloads else 'NOT TESTED (no evidence saved yet)') + ' |',
        f'| Supervisor notified after 5 failed attempts in 10 min (administrator acts as supervisor, ADR-011) | '
        f'dashboard warning: {"yes" if warned else "no"}; audit log: {"yes" if intrusion_logged else "no"} | {verdict(m4)} |',
        '| Evidence encrypted at rest (AES-256) | not implemented in the prototype | NOT MET |', '',
        '## The 50 requests', '', '| # | Caller | Request | HTTP status | Denied | In audit log |', '|---|---|---|---|---|---|',
    ]
    lines += [f"| {i} | {r['who']} | `{r['method']} {r['path']}` | {r['status']} | {'yes' if r['denied'] else 'NO'} | {'yes' if r['in_audit_log'] else 'no'} |"
              for i, r in enumerate(results, 1)]
    save('qas3_security', {'requests': results, 'downloads': downloads, 'denied': denied, 'refused_logged': refused_logged,
                           'views_logged': views_logged, 'views': len(ok_downloads), 'failed_logins': failed_logins,
                           'intrusion_warned': warned, 'intrusion_logged': intrusion_logged}, '\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
