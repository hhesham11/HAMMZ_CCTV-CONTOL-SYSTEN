"""One command that checks every tactic and prints PASS or FAIL for each one.

Run from the project folder:
    python -m evaluation.check_tactics
Monitor is checked on the running system, so start it first (docker compose up -d).
For the test copy add: --project campus-ai-eval
Every other tactic is checked by the automatic tests that prove it. A report is saved in outputs/evaluation/.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from .client import save

ROOT = Path(__file__).resolve().parents[1]

# (quality attribute, tactic, how it works in Campus AI, proof: a list of tests, or a check on the running system)
TACTICS = [
    ('Performance', 'Introduce concurrency', 'The event bus, the 60 s alert check and student loading run in their own threads.', [
        'tests/test_communication.py::test_publish_subscribe',
        'tests/test_alert_management.py::test_escalation_reaches_subscribers_through_the_event_bus',
        'tests/test_intrusion_detection.py::test_warning_reaches_subscribers_through_the_real_event_bus']),
    ('Performance', 'Manage sampling rate', 'One frame every 0.4 s is checked; people are searched only in those frames.', [
        'tests/test_incident_pipeline.py::test_people_are_searched_only_in_the_sampled_frames',
        'tests/test_incident_pipeline.py::test_training_clip_spacing_matches_inference']),
    ('Availability', 'Monitor', 'Docker calls GET /health every 15 s and pings MySQL every 10 s.', 'docker-health'),
    ('Availability', 'Retry', 'A failed database connection is tried up to 5 times (0.5, 1, 2, 4 s waits).', [
        'tests/test_retry.py::test_connection_succeeds_after_temporary_failures',
        'tests/test_retry.py::test_gives_up_after_the_last_attempt',
        'tests/test_retry.py::test_wrong_password_is_not_retried',
        'tests/test_retry.py::test_only_connection_problems_count_as_temporary',
        'tests/test_transactions.py::test_connection_retries_when_the_database_is_not_ready']),
    ('Availability', 'Transactions', 'Each database save is all or nothing: commit, or rollback on any error.', [
        'tests/test_transactions.py::test_success_is_committed',
        'tests/test_transactions.py::test_error_rolls_back_everything']),
    ('Security', 'Detect intrusion', '5 failed logins for one username in 10 minutes raise a warning for the administrator.', [
        'tests/test_intrusion_detection.py::test_fifth_failed_login_raises_one_warning',
        'tests/test_intrusion_detection.py::test_old_failures_do_not_count',
        'tests/test_intrusion_detection.py::test_unknown_usernames_are_counted_too',
        'tests/test_intrusion_detection.py::test_correct_login_still_works_and_raises_nothing',
        'tests/test_intrusion_detection.py::test_warning_reaches_subscribers_through_the_real_event_bus']),
    ('Security', 'Authenticate actors', 'Login with a password (Argon2 hash); a login lasts 1 hour; a made-up token is refused.', [
        'tests/test_security_tactics.py::test_login_needs_the_right_password',
        'tests/test_security_tactics.py::test_made_up_or_expired_token_is_refused']),
    ('Security', 'Revoke access', 'Logout, a password reset or disabling an account ends that user\'s sessions at once.', [
        'tests/test_security_tactics.py::test_logout_ends_the_session',
        'tests/test_security_tactics.py::test_password_reset_and_disabling_end_all_sessions']),
    ('Security', 'Maintain audit trail', 'Changes, refused requests, evidence downloads and logins are logged with user and time.', [
        'tests/test_api.py::test_auth_and_roles']),
]


def run_tests(node_ids):
    """Runs the needed test files once with pytest.
    Returns ({test id: 'passed' | 'failed' | 'skipped'}, {file: why it could not load})."""
    files = list(dict.fromkeys(test.split('::')[0] for test in node_ids))
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / 'results.xml'
        done = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--continue-on-collection-errors',
                               f'--junitxml={report}', *files], cwd=ROOT, capture_output=True, text=True)
        if not report.exists():
            raise SystemExit('pytest did not run:\n' + done.stdout[-2000:] + done.stderr[-2000:])
        results, broken = {}, {}
        for case in ET.parse(report).getroot().iter('testcase'):
            problem = case.find('failure') if case.find('failure') is not None else case.find('error')
            if not case.get('classname'):   # a whole file could not be loaded (for example a missing package)
                lines = [l for l in (problem.text or '').splitlines() if l.startswith('E ')] if problem is not None else []
                broken[case.get('name', '').replace('.', '/') + '.py'] = lines[-1][1:].strip() if lines else 'could not be loaded'
                continue
            test_id = case.get('classname').replace('.', '/') + '.py::' + case.get('name', '')
            results[test_id] = 'failed' if problem is not None else 'skipped' if case.find('skipped') is not None else 'passed'
        return results, broken


def compose_services(project):
    """The containers of the running system as Docker reports them, or None if Docker cannot be asked."""
    command = ['docker', 'compose'] + (['-p', project] if project else []) + ['ps', '--format', 'json']
    try:
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    text = done.stdout.strip()
    if not text:
        return []
    try:
        rows = json.loads(text)
        return rows if isinstance(rows, list) else [rows]
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def docker_check(services):
    """Monitor: Docker's health checks must report the backend and the database as healthy."""
    if not services:
        return 'NOT CHECKED', 'the system is not running: start it with docker compose up -d, then run this again'
    by_name = {s.get('Service'): s for s in services}
    health = {name: (by_name.get(name) or {}).get('Health') or 'no health check' for name in ('backend', 'db')}
    ok = all(value == 'healthy' for value in health.values())
    return ('PASS' if ok else 'FAIL'), f"backend: {health['backend']}, db: {health['db']}"


def main():
    parser = argparse.ArgumentParser(description='Check every tactic and print PASS or FAIL for each.')
    parser.add_argument('--project', default=None, help='Docker Compose project name, for example campus-ai-eval')
    args = parser.parse_args()

    print('Tactic check: running the tests that prove each tactic...\n')
    node_ids = list(dict.fromkeys(t for *_, proof in TACTICS if isinstance(proof, list) for t in proof))
    results, broken = run_tests(node_ids)
    services = compose_services(args.project)

    rows, passed = [], 0
    for quality, tactic, how, proof in TACTICS:
        if isinstance(proof, list):
            outcomes = [(test, results.get(test, 'not run')) for test in proof]
            status = 'PASS' if all(o == 'passed' for _, o in outcomes) else 'FAIL'
            detail = f'{sum(o == "passed" for _, o in outcomes)}/{len(outcomes)} tests passed'
        else:
            outcomes = []
            status, detail = docker_check(services)
        passed += status == 'PASS'
        print(f'{quality:<13} {tactic:<22} {status:<12} {detail}')
        for test, outcome in outcomes:
            why = broken.get(test.split('::')[0])
            print(f'{"":<13}   {outcome.upper():<8} {test}' + (f'   (file could not load: {why})' if outcome == 'not run' and why else ''))
        rows.append({'quality': quality, 'tactic': tactic, 'how': how, 'status': status, 'detail': detail,
                     'tests': [{'test': t, 'outcome': o} for t, o in outcomes]})

    print(f'\n{passed}/{len(TACTICS)} tactics passed')
    lines = ['# Tactic check', '', f'Run: {time.strftime("%Y-%m-%d %H:%M")} with `python -m evaluation.check_tactics`.', '',
             '| Quality attribute | Tactic | How it works in Campus AI | Result | Proof |', '|---|---|---|---|---|']
    lines += [f"| {r['quality']} | {r['tactic']} | {r['how']} | {r['status']} | {r['detail']} |" for r in rows]
    lines += ['', f'**{passed}/{len(TACTICS)} tactics passed.**']
    save('tactics_check', {'tactics': rows, 'passed': passed, 'total': len(TACTICS)}, '\n'.join(lines) + '\n')
    sys.exit(0 if passed == len(TACTICS) else 1)


if __name__ == '__main__':
    main()
