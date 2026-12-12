# Milestone 3 — quality-attribute evidence

Three scripts measure the real system against the response measures in Milestone 1.
They use only Python's standard library (nothing to install) and talk to the backend through its normal API.

| Script | Milestone 1 scenario | What it measures | Time |
|---|---|---|---|
| `evaluation/qas3_security.py` | QAS-3 Security | 50 forbidden requests must all be refused; refused attempts and evidence downloads must be in the audit log | ~2 min |
| `evaluation/qas2_availability.py` | QAS-2 Availability | crashes the backend 5 times and times the automatic recovery (target ≤ 30 s) | ~5 min |
| `evaluation/qas1_performance.py` | QAS-1 Performance | replays 100 test fight clips and times each alert (target: 95% within 8 s) | ~1 hour |

Results are written to `outputs/evaluation/` as a readable `.md` report and a `.json` file.

## Run them

The tests run on a **separate copy of the system with its own empty database** (compose project
`campus-ai-eval`), so your real users, alerts and audit log are not touched. Paste each block into the
terminal from the project folder. The blocks contain no comments on purpose (zsh would break on them).

1. Stop the normal system (your data stays in its volume):

```bash
cd ~/Downloads/CampusAI
docker compose down
```

2. Start the test copy. The first line asks you to choose an admin password for the **test database
only** (10+ characters; nothing is shown while you type). The scripts read it from this terminal; if you
later use another terminal window, they ask you for it.

```bash
read -s "CAMPUS_ADMIN_PASSWORD?Choose a test admin password (10+ characters): " && export CAMPUS_ADMIN_PASSWORD && echo
docker compose -p campus-ai-eval up -d --build
```

3. Run the tests (the last one takes about an hour; `caffeinate` keeps the Mac awake):

```bash
python3 -m evaluation.qas3_security
python3 -m evaluation.qas2_availability
caffeinate -i python3 -m evaluation.qas1_performance --clips 100
```

Optional: also count false alerts on 100 normal clips (another hour):
`caffeinate -i python3 -m evaluation.qas1_performance --clips 100 --normal 100`

4. Stop the test copy and start your normal system again:

```bash
docker compose -p campus-ai-eval down
docker compose up -d
```

## Notes

- If `docker/mysql-init/` contains a database backup, the test copy imports it on its first start, and
  the admin account is your normal one. The scripts then ask for that password.
- The availability test needs `init: true` under `backend` in `docker-compose.yml` (included in this update).
  Without it the crash has no effect and the script says so.
- Each test only adds data to the test database: one or more uploaded clips, alerts and audit rows, and
  two temporary accounts (`qas3_operator_…`, `qas3_auditor_…`) that are deactivated at the end.
- To run the test copy again later, repeat steps 1–4; its database is kept in the `campus-ai-eval_mysql-data` volume,
  and its admin keeps the password you chose the first time.

## Checking every tactic with one command

```bash
python -m evaluation.check_tactics
```

It runs the automatic tests that prove each tactic and prints PASS or FAIL for each one: Introduce concurrency,
Manage sampling rate, Monitor, Retry, Transactions, Detect intrusion, Authenticate actors, Revoke access and
Maintain audit trail (9 tactics). Monitor is read from the running containers, so start the
system first (`docker compose up -d`); for the test copy add `--project campus-ai-eval`. The result is also saved
in `outputs/evaluation/tactics_check_<time>.md`.
