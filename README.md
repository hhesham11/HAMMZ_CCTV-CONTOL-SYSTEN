# HAMMZ_CCTV-CONTROL-SYSTEM — Campus Sentinel AI
A local React + FastAPI graduation prototype. The backend follows service-based, layered and event-driven styles, with a pipe-and-filter video pipeline; the browser and backend use client–server HTTP. Docker packaging: see `DOCKER.md`.

What changed in this version (build `campus-ai-2`) and how it was tested: see `IMPLEMENTATION_REPORT.md`.

**Docker:** to run the three containers (frontend, backend, MySQL) with Docker Desktop instead of two terminals, follow `DOCKER.md`.

## Before installation: retire the old projects (macOS)

1. In every old VS Code terminal press Control+C to stop Uvicorn and Vite. Close old workspaces.
2. Check remaining listeners:

   ```sh
   lsof -nP -iTCP:8000 -sTCP:LISTEN
   lsof -nP -iTCP:5173 -sTCP:LISTEN
   ```

   For each PID printed, check `ps -p PID -o pid,command` and `lsof -a -p PID -d cwd`. Replace PID with the actual number. Only if it is your old Campus Sentinel server, stop it with `kill PID`. Repeat the listener checks. Do not terminate MySQL (port 3306) or unrelated programs. New ports are 8001 and 5175.
3. Before deleting old folders, copy your student photos/CSV, RLVS dataset, trained weights (if any) and optional `storage/users.sqlite3` to a separate backup. Use Finder → Downloads, select only your old CampusSentinelAI project folders, move to Trash (Command+Delete). Keep the backup until Campus AI is working. Do not empty Trash prematurely. Old MySQL data is not deleted. There is no need to uninstall Python, Node or MySQL.
4. Extract this archive to Downloads. Open `CampusAI` via VS Code → File → Open Folder.

## Database setup (once)

MySQL must be running. You previously created `campus@localhost` with a password. Create a fresh database so old table versions do not interfere. Run from the project root:

```sh
mysql -u root -p < scripts/setup_mysql.sql
```

Enter the **root** password. This grants the existing `campus` account privileges on the new `campus_ai` schema. If that account does not exist, log in as root, create it with your own strong password, and run the SQL again. Do not drop `campus_sentinel`.

### Backup before upgrading to campus-ai-2

This version adds one new table, `face_verification_results`, with `CREATE TABLE IF NOT EXISTS`. No existing table is altered or emptied; a `student_verifications` table left by an earlier project version is kept untouched and its records are shown read-only as "earlier version" (the roster table is re-imported from the CSV at every startup, as before). Take a backup first anyway:

```sh
mkdir -p "$HOME/CampusAI-backups"
mysqldump -u root -p --single-transaction --routines --triggers campus_ai > "$HOME/CampusAI-backups/campus_ai-$(date +%Y%m%d-%H%M).sql"
```

To restore into a separate database for checking: `mysql -u root -p -e 'CREATE DATABASE campus_ai_restore'` then `mysql -u root -p campus_ai_restore < the-backup.sql`.

## Terminal 1 — backend

Recommended Python 3.11 or 3.12 on Apple Silicon. Confirm with `python3 --version`; use a supported interpreter explicitly if your default is different. From CampusAI:

```sh
cd "$HOME/Downloads/CampusAI"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export CAMPUS_DB_NAME=campus_ai
read -s 'CAMPUS_DB_PASSWORD?Existing campus MySQL password: '
export CAMPUS_DB_PASSWORD
printf '\n'
read -s 'CAMPUS_ADMIN_PASSWORD?New admin password (10+ characters): '
export CAMPUS_ADMIN_PASSWORD
printf '\n'
python -m uvicorn server.main:app --host 127.0.0.1 --port 8001
```

The app creates tables and imports `datasets/students/students.csv`. Login username is `admin`; password is the one supplied on the first successful startup. Changing the environment variable later does not reset existing accounts. Sessions expire after 1 hour and are not persisted across a backend restart. MySQL account/password is distinct from website account/password.

Optional existing account migration: after exporting the DB environment variables but BEFORE starting Uvicorn, run `python -m scripts.import_users '/path/to/backup/users.sqlite3'` (or `users.json`). This imports existing Argon2 password hashes without overwriting accounts. Old recordings, detection histories and alerts are not migrated; leave the old database intact if you need them.

The first start after this update installs DeepFace and TensorFlow (`pip install -r requirements.txt`). DeepFace reuses `~/.deepface/weights/retinaface.h5` and `~/.deepface/weights/arcface_weights.h5`; nothing is downloaded if they are there.

Health: http://127.0.0.1:8001/health should return build `campus-ai-2` and `student_verification` = `READY` a few seconds after startup (`LOADING` while TensorFlow starts, `MODEL_UNAVAILABLE` if DeepFace is not installed). Swagger: http://127.0.0.1:8001/docs.

## Terminal 2 — frontend

```sh
cd "$HOME/Downloads/CampusAI/frontend"
npm install
npm run build
npm run dev
```

Open only **http://127.0.0.1:5175**. You should see Campus AI branding and `Campus AI · v1` after login. If 5175 or 8001 is occupied, inspect listeners as above and stop only the relevant old process. Both terminals must remain running.

## Dashboards

Admin: User management (create accounts, change roles, enable/disable, reset passwords), Student verification, Incident detection, Audit. Operator: the same Student verification page, read-only (shared camera view, verification results, detection history, roster; no camera control or recording downloads). Auditor: read-only audit logs only. The old extra pages are removed. User management is the previous implementation with MySQL replacing SQLite. Role checks are applied on the server for all feature endpoints.

## Student verification (camera)

Reference roster: `datasets/students/students.csv` (`student_id,image_path,student_name`) with photos in `datasets/students/images/` (`hussien.jpg`, `jaida.jpg`, `mariam.jpg`, `zeina.jpg`). The CSV now uses relative paths such as `images/hussien.jpg`; the original file is kept as `students.original.csv`. If a path in the CSV does not exist, the backend also looks for the same file name in `images/` and, as a last resort, a single photo named after the student's first name (`jaida.jpg` for "jaidaa"). The roster is imported at startup and then each photo is enrolled: RetinaFace must find exactly one face, and ArcFace stores its embedding in memory.

As administrator open **Student verification → Open camera** and stand in front of the laptop. About once per second the browser sends a snapshot. The backend runs YOLO (anonymous person tracks), RetinaFace (faces) and ArcFace (one embedding per face) and compares each face with every enrolled student:

- **Green box, name · ID** — the closest student is within DeepFace's ArcFace cosine-distance threshold (0.68 by default) and clearly closer than the next student (margin 0.05).
- **Red box, Not Matched** — no enrolled student is close enough, or two students are too close to call. The nearest identity is not shown.
- **Grey box, Unverified** — models still loading, face too small to compare, or verification unavailable.

There is no student ID entry, QR code or reference-photo selection. A result is saved in MySQL (`face_verification_results`) when it repeats on two consecutive processed frames — each verified student once per camera session, and each unknown (Not Matched) person once per session — and published as a `VerificationCompleted` event that is written to the audit log. A match is final — there is no manual confirm/reject step. The page also lists the roster with each student's enrollment status (for example *Reference photo missing* or *No face found in photo*).

Thresholds can be changed without code edits: `CAMPUS_ARCFACE_THRESHOLD` (cosine distance) and `CAMPUS_ARCFACE_MARGIN`. Only one camera session runs at a time; a second one is refused until the first stops (or after 10 s without frames).

The browser records video without audio, sends ordered chunks to MySQL, and the operator sees the shared annotated snapshot in a different browser/private session (read-only, not continuous streaming). Download completed recordings as admin. Stop the camera before navigation/sign-out; closing the page can leave a recording open/incomplete. Test with consenting volunteers only; stored footage and identity results are sensitive. This prototype does not implement encryption at rest or automatic retention.

## Incident training (when RLVS is available)

Dataset: https://www.kaggle.com/datasets/mohamedmustafa/real-life-violence-situations-dataset

Download and extract RLVS locally (keep it out of the frontend and out of Git). From the project root, in the virtual environment:

```sh
python -m pip install -r requirements-training.txt
python -m training.prepare_dataset --source "$HOME/Downloads/RLVS"      # validate + split into datasets/incidents
python -m training.train_incident --epochs 1 --limit-per-class 20        # smoke run: checks the whole pipeline in minutes
python -m training.train_incident --epochs 5 --device auto               # real run (overwrites the smoke-run weights)
python -m training.evaluate_incident --split test                        # optional: re-evaluate the saved checkpoint
```

`prepare_dataset` skips unreadable/too-short videos and byte-identical duplicates, groups near-duplicate videos (re-encoded copies) so a group never spans train/validation/test, and records the seeded split in `datasets/incidents/split_manifest.json`. Destination must be empty.

`train_incident` fine-tunes X3D-XS (Kinetics-400 pretrained; the first run downloads these weights once) on 4 RGB frames at 160×160 spaced 0.4 s apart — exactly what inference uses. It keeps the checkpoint with the best validation macro F1 as `weights/x3d_fight.pt` and writes held-out test metrics (accuracy, per-class precision/recall/F1, confusion matrix) to `outputs/incident_test_metrics.json` plus metadata to `weights/x3d_fight.json`. On Apple Silicon `--device auto` uses MPS with CPU fallback; use `--device cpu` if MPS fails. A MacBook Air trains slowly; start with the smoke run.

The Incident detection page shows the real model status: *not trained yet* (no weights — uploads still run person detection but every clip reports `MODEL_NOT_READY`), or the training date and test metrics from `weights/x3d_fight.json`, with a warning if the weights come from a smoke run. With weights present, uploads are classified and an alert is created after two consecutive possible-fight predictions with confidence ≥ 0.8. Predictions require human review. This is a demo, not a safety-critical classifier.

## Tests

```sh
python -m pytest -q
```

The regular tests use explicit local test adapters and fake AI models; they do not verify real MySQL or camera inference. Real-model check for student verification (needs the four photos and DeepFace):

```sh
CAMPUS_RUN_FACE_TEST=1 python -m pytest -q -s tests/test_face_verification_real.py
```

It checks that every photo enrolls with one face, that different students are not within the threshold of each other, and that a mirrored copy of each photo still verifies as the same student, printing the distances. The opt-in MySQL test requires a separate `campus_ai_test` schema with privileges granted to the campus user. Set `CAMPUS_DB_NAME=campus_ai_test CAMPUS_RUN_MYSQL_TEST=1` for that test only, then unset those settings or restore `campus_ai` before running the app. The test does not drop your database. Run `npm run build` locally to confirm the production build. The first real YOLO invocation may download weights. Real camera, recording, database integration, and model training require local testing.

See ARCHITECTURE.md for the actual function calls and explanations for your graduation discussion.


---

## Public Repository Limitations

The private database export, student records, biometric data,
surveillance recordings, training datasets, credentials and
AI model weights are intentionally excluded.

Required model weights must be obtained separately.
A clean MySQL database must be configured before deployment.
Docker initialization without the original database export
has not yet been verified.

The original four graduation project milestone PDFs are
preserved in this repository.
