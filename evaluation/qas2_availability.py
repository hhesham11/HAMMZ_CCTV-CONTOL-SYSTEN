"""QAS-2 Availability evidence: a fault-injection experiment (tactics: health monitoring + automatic restart).

What it does, several times (trials):
  1. Checks the backend is healthy and remembers how many alerts and audit rows exist.
  2. Crashes the backend on purpose: SIGKILL of the server process inside the container (like an
     out-of-memory kill). Nothing is shut down cleanly.
  3. Polls GET /health every 0.25 s and measures how long until the service answers again (MTTR).
  4. Checks the saved data survived (alerts and audit rows are still there) and whether users had
     to sign in again (sessions are kept in memory, so a crash signs everyone out).

Milestone 1 response measure: service restored in <= 30 s. (99% availability over a 7-day run and
"<= 60 s of video unanalysed" need a long live-stream test and are reported as not measured.)

It uses `docker compose`, so run it from the project folder while the stack is up:
    python3 -m evaluation.qas2_availability --project campus-ai-eval --trials 5
It only restarts the backend container; the database and its volume are not touched.
"""
import argparse
import statistics
import subprocess
import time
from .client import admin_session, health, save, wait_until_healthy, BASE

# Runs inside the backend container: kill -9 the uvicorn server process (not this helper itself).
CRASH = ("import os,signal\n"
         "me=os.getpid()\n"
         "for p in os.listdir('/proc'):\n"
         "    if p.isdigit() and int(p)!=me:\n"
         "        try: cmd=open('/proc/'+p+'/cmdline','rb').read()\n"
         "        except OSError: continue\n"
         "        if b'uvicorn' in cmd: os.kill(int(p),signal.SIGKILL); print('killed',p)\n")


def compose(project, *args):
    return subprocess.run(['docker', 'compose', '-p', project, *args], capture_output=True, text=True)


def restart_count(project):
    cid = compose(project, 'ps', '-q', 'backend').stdout.strip()
    out = subprocess.run(['docker', 'inspect', '-f', '{{.RestartCount}}', cid], capture_output=True, text=True).stdout.strip()
    return int(out) if out.isdigit() else None


def counts(admin):
    alerts = admin.call('GET', '/alerts')
    audit = admin.call('GET', '/audit/logs')
    return (len(alerts[1]) if alerts[0] == 200 else None), (max((r['id'] for r in audit[1]), default=0) if audit[0] == 200 else None)


def trial(project, admin, limit):
    wait_until_healthy()
    alerts_before, audit_before = counts(admin)
    token_before = admin.token
    restarts_before = restart_count(project)
    crash = compose(project, 'exec', '-T', 'backend', 'python', '-c', CRASH)
    t0 = time.monotonic()
    if 'killed' not in crash.stdout:
        raise SystemExit('Could not crash the backend process:\n' + crash.stdout + crash.stderr)
    went_down = None
    while time.monotonic() - t0 < limit:
        up = health(timeout=1)
        if not up and went_down is None:
            went_down = time.monotonic() - t0
        if up and went_down is not None:
            break
        time.sleep(0.25)
    else:
        if went_down is None:
            raise SystemExit('The backend never went down. Check that docker-compose.yml has "init: true" under backend '
                             'and recreate the stack (docker compose -p <project> up -d --build).')
        return {'restored': False, 'down_detected_s': round(went_down, 2), 'mttr_s': None}
    mttr = time.monotonic() - t0
    session_survived = admin.call('GET', '/alerts')[0] == 200 and admin.token == token_before  # Session.call re-logs in on 401
    alerts_after, audit_after = counts(admin)
    return {'restored': True, 'down_detected_s': round(went_down, 2), 'mttr_s': round(mttr, 2),
            'restart_count_before': restarts_before, 'restart_count_after': restart_count(project),
            'alerts_before': alerts_before, 'alerts_after': alerts_after,
            'data_kept': alerts_after is not None and alerts_before is not None and alerts_after >= alerts_before
                         and audit_after is not None and audit_after >= (audit_before or 0),
            'users_signed_out': not session_survived}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', default='campus-ai-eval', help='docker compose project name of the running stack')
    parser.add_argument('--trials', type=int, default=5)
    parser.add_argument('--target', type=float, default=30.0, help='QAS-2 target in seconds')
    args = parser.parse_args()
    if compose(args.project, 'ps', '-q', 'backend').stdout.strip() == '':
        raise SystemExit(f'No running backend in compose project "{args.project}". Start it first (see evaluation/README.md).')
    print(f'QAS-2 availability test against {BASE} (compose project {args.project}), {args.trials} trials')
    admin = admin_session()
    trials = []
    for i in range(1, args.trials + 1):
        result = trial(args.project, admin, limit=180)
        trials.append(result)
        print(f"  trial {i}: " + (f"back in {result['mttr_s']} s (down after {result['down_detected_s']} s), "
                                  f"data kept: {result['data_kept']}, users signed out: {result['users_signed_out']}"
                                  if result['restored'] else 'NOT restored within 180 s'))
        time.sleep(12)  # Docker resets its restart back-off after a container runs 10 s
    restored = [t['mttr_s'] for t in trials if t['restored']]
    met = len(restored) == len(trials) and max(restored) <= args.target
    lines = ['# QAS-2 Availability — fault-injection results', '',
             f'Run: {time.strftime("%Y-%m-%d %H:%M")} against `{BASE}`, compose project `{args.project}` '
             f'(script `evaluation/qas2_availability.py`).', '',
             'Fault: SIGKILL of the backend server process inside its container (simulated crash / out-of-memory kill). '
             'Detection and recovery: Docker restart policy `unless-stopped` with `init: true`; health checked with `GET /health` every 0.25 s.', '',
             '| Trial | Down detected after (s) | Restored after (s) | Data kept | Users had to sign in again |', '|---|---|---|---|---|']
    lines += [f"| {i} | {t['down_detected_s']} | {t['mttr_s'] if t['restored'] else 'not restored'} | {t.get('data_kept')} | {t.get('users_signed_out')} |"
              for i, t in enumerate(trials, 1)]
    if restored:
        lines += ['', f'Mean time to restore: {statistics.mean(restored):.1f} s, worst: {max(restored):.1f} s '
                      f'(target ≤ {args.target:.0f} s): **{"MET" if met else "NOT MET"}**.']
    lines += ['', 'Not measured here: 99% availability over a 7-day run (needs MTTF from a long run), and "≤ 60 s of video '
                  'unanalysed" (the prototype analyses uploaded files; an upload in progress during a crash is lost and must be sent again).']
    save('qas2_availability', {'trials': trials, 'target_s': args.target, 'met': met}, '\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
