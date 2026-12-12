"""QAS-1 Performance evidence: time until a fight alert is visible, over replayed test fight clips.

Milestone 1 response measure: for 95% of fights the alert is shown within 8 s of fight onset,
measured over 100 replayed test incidents. QAS-7 allows replaying recorded clips instead of cameras.

For each clip from the held-out test set (datasets/incidents/test/violent, never used in training):
  * upload it through the real API (POST /analyze), exactly like the Incident detection page;
  * a second thread polls GET /alerts every 0.25 s, like the dashboard, to see when the alert appears;
  * from the response: where in the video the alert was raised (seconds of footage needed).

Two numbers per fight clip:
  seen_s   wall-clock time from starting the upload until the alert is readable through the API;
  live_s   estimated time-to-alert if the same footage arrived live from a camera:
           max(footage needed, seen_s) + 2 s (the dashboard polls every 2 s), with fight onset = 0
           (RLVS fight clips show fighting from the start; there are no per-clip onset labels).
A clip with no alert counts as a miss (not shown within 8 s).

Optional --normal N also replays N normal test clips and counts false alerts (Milestone 2 OI4, R4).
Run:  python3 -m evaluation.qas1_performance --clips 100
"""
import argparse
import statistics
import threading
import time
from pathlib import Path
from .client import admin_session, percentile, save, wait_until_healthy, BASE

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_POLL_S = 2.0
VIDEO = ('.mp4', '.avi', '.mov')


class AlertWatcher(threading.Thread):
    """Polls GET /alerts like the dashboard and remembers when the first new alert shows up."""

    def __init__(self, admin, known):
        super().__init__(daemon=True)
        self.admin, self.known, self.seen_at, self.stop = admin, known, None, threading.Event()

    def run(self):
        while not self.stop.is_set() and self.seen_at is None:
            try:
                status, rows = self.admin.call('GET', '/alerts', timeout=10)
                if status == 200 and any(a['alert_id'] not in self.known for a in rows):
                    self.seen_at = time.monotonic()
            except OSError:
                pass
            self.stop.wait(0.25)


def alert_ids(admin):
    status, rows = admin.call('GET', '/alerts')
    return {a['alert_id'] for a in rows} if status == 200 else set()


def replay(admin, clip):
    known = alert_ids(admin)
    watcher = AlertWatcher(admin, known)
    watcher.start()
    t0 = time.monotonic()
    status, result = admin.call('POST', '/analyze', files={'file': (clip.name, clip.read_bytes(), 'video/mp4')})
    t1 = time.monotonic()
    watcher.join(timeout=3)  # give the poller a last chance after the upload returned
    watcher.stop.set()
    if status != 200 or not isinstance(result, dict):
        return {'clip': clip.name, 'error': f'HTTP {status}'}
    alerts = sorted(result.get('alerts', []), key=lambda a: a['timestamp_seconds'])
    samples = result.get('samples', [])
    duration = (samples[-1]['timestamp_seconds'] + 0.4) if samples else None
    row = {'clip': clip.name, 'detected': bool(alerts), 'alerts': len(alerts), 'processing_s': round(t1 - t0, 2),
           'duration_s': round(duration, 2) if duration else None,
           'realtime_factor': round((t1 - t0) / duration, 2) if duration else None}
    if alerts:
        footage = alerts[0]['timestamp_seconds']
        seen = (watcher.seen_at - t0) if watcher.seen_at else (t1 - t0)
        row.update(footage_needed_s=footage, confidence=alerts[0].get('confidence'), seen_s=round(seen, 2),
                   live_s=round(max(footage, seen) + DASHBOARD_POLL_S, 2))
    return row


def clips(folder, n):
    files = sorted(p for p in folder.glob('*') if p.suffix.lower() in VIDEO)
    if not files:
        raise SystemExit(f'No video clips in {folder}. Run training.prepare_dataset first (see README).')
    return files[:n]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--clips', type=int, default=100, help='number of fight clips to replay (Milestone 1: 100)')
    parser.add_argument('--normal', type=int, default=0, help='also replay this many normal clips to count false alerts')
    parser.add_argument('--folder', type=Path, default=ROOT / 'datasets' / 'incidents' / 'test')
    parser.add_argument('--target', type=float, default=8.0)
    args = parser.parse_args()
    wait_until_healthy()
    admin = admin_session()
    status, model = admin.call('GET', '/incidents/model-status')
    if status != 200 or model.get('state') != 'READY':
        raise SystemExit('The fight-detection model is not ready on this server (weights/x3d_fight.pt missing?).')
    fights, normals = clips(args.folder / 'violent', args.clips), clips(args.folder / 'normal', args.normal) if args.normal else []
    print(f'QAS-1 performance test against {BASE}: {len(fights)} fight clips' + (f' + {len(normals)} normal clips' if normals else ''))

    rows = []
    for i, clip in enumerate(fights, 1):
        row = replay(admin, clip)
        rows.append(row)
        live = [r['live_s'] for r in rows if 'live_s' in r]
        print(f"  fight {i}/{len(fights)} {clip.name}: " + (row.get('error') or
              (f"alert after {row['footage_needed_s']} s of footage, visible after {row['seen_s']} s, live estimate {row['live_s']} s"
               if row['detected'] else 'no alert')) + (f"   (p95 so far {percentile(live, 95)} s)" if live else ''))
    false_alerts = []
    for i, clip in enumerate(normals, 1):
        row = replay(admin, clip)
        false_alerts.append(row)
        print(f"  normal {i}/{len(normals)} {clip.name}: " + (row.get('error') or ('FALSE ALERT' if row['detected'] else 'no alert')))

    ok = [r for r in rows if 'error' not in r]
    detected = [r for r in ok if r['detected']]
    within = [r for r in detected if r['live_s'] <= args.target]
    share = len(within) / len(ok) if ok else 0
    live = [r['live_s'] for r in detected]
    seen = [r['seen_s'] for r in detected]
    rtf = [r['realtime_factor'] for r in ok if r['realtime_factor']]
    fp = sum(r.get('detected', False) for r in false_alerts)
    hours = sum(r['duration_s'] or 0 for r in false_alerts) / 3600
    stat = lambda v, p: f'{percentile(v, p):.1f}' if v else '—'
    lines = ['# QAS-1 Performance — results', '',
             f'Run: {time.strftime("%Y-%m-%d %H:%M")} against `{BASE}` (script `evaluation/qas1_performance.py`). '
             f'Clips: held-out RLVS test set (`{args.folder.relative_to(ROOT) if args.folder.is_relative_to(ROOT) else args.folder}`), replayed one at a time.', '',
             '| Measure | Result |', '|---|---|',
             f'| Fight clips replayed | {len(ok)} (errors: {len(rows) - len(ok)}) |',
             f'| Fights detected (an alert was raised) | {len(detected)}/{len(ok)} ({100 * len(detected) / max(1, len(ok)):.1f}%) |',
             f'| Footage needed before the alert (median / p95) | {stat([r["footage_needed_s"] for r in detected], 50)} s / {stat([r["footage_needed_s"] for r in detected], 95)} s |',
             f'| Alert visible after upload start (median / p95) | {stat(seen, 50)} s / {stat(seen, 95)} s |',
             f'| Estimated live time-to-alert (median / p95) | {stat(live, 50)} s / {stat(live, 95)} s |',
             f'| Processing speed (median real-time factor; < 1 = faster than real time) | {statistics.median(rtf):.2f} |' if rtf else '| Processing speed | — |',
             f'| **Fights alerted within {args.target:.0f} s** | **{len(within)}/{len(ok)} = {100 * share:.1f}%** (target ≥ 95%): **{"MET" if share >= 0.95 else "NOT MET"}** |']
    if normals:
        lines.append(f'| False alerts on normal clips | {fp}/{len(normals)} clips ({fp / hours:.0f} per camera-hour of footage) |' if hours else f'| False alerts on normal clips | {fp}/{len(normals)} |')
    lines += ['', '## Method and limits', '',
              '- One clip at a time on the single prototype server (Docker on the Mac, CPU only: Docker cannot use the Apple GPU). '
              'Milestone 1 assumes 10 cameras at 10 fps; that load was not reproduced, so this measures one stream.',
              f'- Live estimate = max(footage needed, time until the alert was visible) + {DASHBOARD_POLL_S:.0f} s dashboard refresh. '
              'Fight onset is taken as 0 s because the RLVS fight clips show fighting from the start.',
              '- The alert rule needs two positive 4-frame windows in a row (frames every 0.4 s), so the earliest possible alert is at 1.6 s of footage.', '',
              '## Per clip', '', '| Clip | Alert | Footage needed (s) | Visible after (s) | Live estimate (s) | Processing (s) |', '|---|---|---|---|---|---|']
    lines += [f"| {r['clip']} | {'yes' if r.get('detected') else r.get('error', 'no')} | {r.get('footage_needed_s', '—')} | {r.get('seen_s', '—')} | {r.get('live_s', '—')} | {r.get('processing_s', '—')} |" for r in rows]
    save('qas1_performance', {'fights': rows, 'normals': false_alerts, 'target_s': args.target, 'share_within_target': share}, '\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
