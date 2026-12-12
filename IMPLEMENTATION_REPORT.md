# Campus AI — implementation report (build campus-ai-2)

**Update M3-5 (one command for every tactic):**
- `python -m evaluation.check_tactics` runs the tests that prove each tactic and prints PASS or FAIL for each of the team's 9 tactics, with each test's result under it. Monitor is read from the running containers (`docker compose ps`). The report is saved in `outputs/evaluation/tactics_check_<time>.md`.
- New tests so every tactic has its own proof: `tests/test_transactions.py` (commit, rollback, and connection() using retry; fake MySQL driver) and `tests/test_security_tactics.py` (authenticate actors and revoke access).

**Update M3-4 (two missing tactics: retry and detect intrusion):**
- Availability tactic "retry" in `server/database.py`: `connect_with_retry` tries a failed MySQL connection up to 5 times, waiting 0.5, 1, 2 and 4 s. Only "cannot reach the server" errors are retried (MySQL errors 1040, 1053, 2002, 2003, 2005, 2006, 2013, 2055); a wrong password is not. Only the connect step is retried, never a query, so nothing is saved twice. Settings: `CAMPUS_DB_CONNECT_ATTEMPTS`, `CAMPUS_DB_RETRY_DELAY_SECONDS`.
- Security tactic "detect intrusion" in `server/services/user_management/service.py`: failed logins are counted per username; 5 inside 10 minutes publish a new `IntrusionSuspected` event (one warning per burst). Audit Logging records it with status `ALERT` (`server/main.py`), `GET /security/warnings` (administrator only) returns the latest warnings, and the administrator's dashboard shows a red "Possible intrusion detected" pop-up (`frontend/src/App.jsx`). Settings: `CAMPUS_FAILED_LOGIN_LIMIT`, `CAMPUS_FAILED_LOGIN_WINDOW_SECONDS`. Warnings are kept in memory; the audit log keeps the permanent record.
- `evaluation/qas3_security.py` now makes 5 failed logins and checks the dashboard warning and the audit log, so the QAS-3 row "supervisor notified after 5 failed attempts" is measured instead of marked not built.
- Tests: `tests/test_retry.py` (4), `tests/test_intrusion_detection.py` (5), and new assertions at the end of `test_auth_and_roles` in `tests/test_api.py`.

**Update M3-3 (Milestone 3, performance fix after the first QAS-1 run):**
- First QAS-1 run (2026-12-10, 100 RLVS fight clips, MacBook Air, Docker, CPU only): 96/100 detected, but only 1/100 alerted within 8 s (median 11.8 s, p95 21.4 s). The model needed only 1.6 s of video (median), but analysis took about 6 s per second of video.
- Cause in the code: `VideoService.process` ran the person detector (YOLOv8n + ByteTrack) on every frame (about 30 per second), although the fight model uses one frame every 0.4 s and its decision does not depend on the people count.
- Fix 1, tactic "manage sampling rate": people are now searched only in the sampled frames (one every 0.4 s, the same frames the fight model uses), about 12x fewer detector calls at 30 fps. Trade-off: person tracks are less smooth (ByteTrack sees 2.5 frames per second). Student verification has its own detector and is unchanged.
- Fix 2, tactic "increase efficiency": `AlertService` saves only the alert that changed instead of rewriting every stored alert on each change (that cost grew with the number of alerts and held the lock `GET /alerts` waits on). `AlertRepository.save` upserts the alerts it is given; the test double does the same.
- Tests: `test_people_are_searched_only_in_the_sampled_frames`, `test_each_change_saves_only_the_alert_that_changed`. QAS-1 must be run again to measure the effect.

**Update M3-2 (Milestone 3, part 2):**
- FR-03: the upload form asks for the camera name or location (default "Camera 1"); it is kept in the IncidentDetected event and on the alert. For every alert, `EvidenceClipper` (last filter of the Pipe-and-Filter pipeline, `video_processing/evidence.py`) cuts a short clip from 6 s before to 2 s after the moment the alert was raised; it is stored in MySQL (`evidence_clips`, `evidence_clip_chunks`, one transaction) and downloadable by the administrator from the alert card (`GET /recordings/clips/{alert_id}`, audited). A clip that cannot be made never stops the analysis (the alert just has no clip; the error is logged). Alert history shows the camera.
- Tests: `tests/test_evidence.py` (clip window, unreadable input, camera + clip on every alert, clip failure keeps the alert); API and architecture tests extended; browser test 40/40.

**Update M3-1 (Milestone 3, part 1):**
- FR-05: an optional comment (max 500 characters) can be added when confirming or dismissing an alert; it is shown in Alert history and in the auditor's review list.
- FR-06: an alert still pending 60 s after it was raised (`CAMPUS_ESCALATION_SECONDS`) is escalated once. `AlertService.escalate_overdue` publishes `AlertEscalated` (Event-Driven); Audit Logging records it; the administrator gets a red pop-up (also at login), the alert card and Alert history show it. Roles unchanged: the administrator reviews alerts and acts as supervisor (to be recorded as an ADR, as it differs from M1, where the operator reviews and a supervisor gets escalations).
- FR-12 / QAS-3: the audit middleware now also logs every evidence download (`GET /recordings/...`, `GET /students/recordings/{id}`) and every refused request (401/403).
- QAS-2: the backend container runs with `init: true`, so a crashed server process stops the container and Docker's restart policy brings it back.
- New `tests/test_architecture.py` (9 architecture-conformance rules) and `tests/test_alert_management.py`; `tests/test_api.py` extended (comment, refused/download audit rows).
- New `evaluation/` scripts for QAS-1, QAS-2 and QAS-3 evidence; see `evaluation/README.md`.

**Update 3.0:**
- The operator opens their own camera, with the same live verification as the administrator. Recordings are saved, but only the administrator can list or download them. The read-only mirror of the administrator's camera was removed (`GET /students/camera`, the server-side snapshot drawing and its tests).
- New **Alert history** page for the administrator and the auditor: counts, a status filter, and who reviewed each alert and when. `GET /alerts` is now readable by the auditor; reviewing stays administrator-only.
- An arrow on every history table (Student verification and Incident detection) minimises or maximises it. A minimised panel still shows its count or result. On the Incident page only the newest analysis starts open, and only alerts that still need review get Confirm/Dismiss cards.
- Light/dark mode switch on the login page and in the side menu. It remembers the choice in the browser and starts from the computer's own setting.
- No technology details in the user interface: no model names, distances, thresholds, file paths or database names. Messages from the server to users are plain too; technical details stay in the server log.
- Every backend and frontend file starts with a short comment naming its service, its layer and the architecture style it applies. Methods called from other code have a `Called by:` comment. `ARCHITECTURE.md` now lists all five styles, including Pipe-and-Filter.
- Checked: unit tests here (`test_api.py` must be run on the Mac), and a 32-check browser test against a mock backend covering roles, the operator camera, collapsible tables, alert history, no technology words and light/dark mode.

**Update 2.9:** `IncidentService` now keeps its alert state (the "2 in a row" counter and "incident in progress") per video. Correction: in the running system `build_video_service()` already creates a fresh `IncidentService` for every upload, so uploads were never affected. The change only matters if one service instance is reused for several videos, for example in a future live incident mode. Two pipeline tests cover the per-video behavior. Section 3 records the real X3D training results.

**Update 2.8:** fixes saving the trained X3D model. PyTorchVideo's Swish activation is a custom Python autograd function that TorchScript cannot export (`Could not export Python function call 'SwishFunction'`). After loading the pretrained weights it is swapped for PyTorch's built-in `nn.SiLU`, which is the same function (x·sigmoid(x), same gradient, no weights). Every save now traces the model, reloads the file, checks that its outputs match the trained model, and only then replaces `weights/x3d_fight.pt` atomically. The training script runs this export check before the first epoch, so the problem can no longer appear at the end of a long run. New test: `tests/test_incident_export.py` (runs where the training requirements are installed). Epoch lines now show their duration.

**Update 2.7:** `training/prepare_dataset.py` no longer stops when the same video file is filed under both Violence and NonViolence (found in RLVS). Every copy of such a file is excluded from both classes, because neither label can be trusted, and each one is listed in the output and in `split_manifest.json`. The script now also prints progress. Includes the 2.6 change (the real face test prints the full distance table before asserting).

**Update 2.5:** the backend `Dockerfile` is now built for slow or unstable internet: no `apt-get` step (OpenCV is swapped for the headless build, which needs no system graphics libraries), big downloads in separate cached steps, a persistent pip download cache, and pip retries/resumable downloads. A failed build continues where it stopped.

**Update 2.4:** Operator now sees the same Student Verification page as the administrator, read-only (shared camera view, verification results, detection history, roster; no camera control or recording downloads). Administrators can reset any account's password in User management (`PATCH /users/{username}/password`, Argon2-hashed, signs that user out, audited). Docker setup added: `Dockerfile` (backend), `frontend/Dockerfile` + `frontend/nginx.conf`, `docker-compose.yml` (frontend, backend, MySQL 8.4 with health checks and a persistent volume; your backup is imported on first start from `docker/mysql-init/`), `.dockerignore` files, updated `.env.example`, and `DOCKER.md`. Small code changes for Docker: CORS origins from `CAMPUS_CORS_ORIGINS` (same default), frontend API address from `VITE_API_URL` (same default), YOLO weights always kept in `weights/`. Tested here: `docker compose config` is valid; the images were **not built** here (no Docker daemon) — first build happens on your Mac.

**Update 2.3:** as you decided, a match is final: the Confirm/Reject review step was removed from the page, the API (`PATCH /students/verifications/{id}` no longer exists) and the new table. This changes M1 constraint **B2** ("identity results require human review"); update B2 in the SRS and ADR-010 below. If update 2.2 already created `face_verification_results` on your Mac, its three review columns simply stay unused.

**Update 2.2:** new verification results are stored in `face_verification_results`. Your database already had a `student_verifications` table from an earlier project version (different columns, 4 records), which made the results list fail with `Unknown column 'recording_id'`. That table is untouched, and its records are shown read-only as "earlier version". Startup now checks the new table's columns, and a database error while saving a result is shown on the page without stopping the live camera.

**Update 2.1:** the three lists on the Student Verification page now load independently (one failing request no longer empties the others; each list shows its own error), the history/recordings queries tolerate rows written by earlier versions, and verified students are saved even when the YOLO track ID changes between snapshots.

Scope of this round, in the agreed order: **(1) inspection, (2) Student Verification, (3) Incident Detection (X3D)**. Alert escalation, the full permission audit, Docker and the database migration come next and are not part of this build.

Baseline: the uploaded `CampusAI.zip`. No files were moved or renamed, no service was merged or split, and no existing table is altered.

---

## 1. Inspection: documentation vs. code

| # | Finding | What was done |
|---|---|---|
| 1 | The brief says RetinaFace/ArcFace verification with a "Possible Match" result already existed. The uploaded code had none: faces came from OpenCV Haar and every face was `UNVERIFIED`. | Built on the uploaded code, as you chose. RetinaFace + ArcFace were added inside the existing `student_verification` service. |
| 2 | The brief lists `student_verification/identity_model.py`; it did not exist (the folder had `model.py`). | Added `identity_model.py` as the model adapter. `model.py` (Haar) is kept as the fallback while the models load. |
| 3 | `students.csv` pointed to `/Users/macbook/Downloads/PHOTO-2026-04-22-…jpg`, but the brief says the photos are `datasets/students/images/{hussien,jaida,mariam,zeina}.jpg`. The zip contains no photos. | The CSV now uses `images/<name>.jpg`; the original is kept as `students.original.csv`. The backend resolves both forms (see README). |
| 4 | Milestone 1 says the identity comes from the **Student ID card**; this brief forbids ID entry and QR codes. | As you decided, the enrolled reference photos are the identity context: each face is compared with every enrolled student. **This differs from M1 and should be recorded as an ADR (constraint O3)** — draft in §7. |
| 5 | M1/M2 name a *security supervisor* role; the code and this brief have Administrator, Operator and Auditor only. | Not changed. Flag for your SRS/defence. |
| 6 | FR-06 (re-alert after 60 s unacknowledged), FR-07 (retention), AES-256 at rest, and "notify supervisor after 5 failed logins" (QAS-3) are not implemented. | Not part of this round. FR-06 belongs to the Alert Management milestone. |
| 7 | QAS-3 / FR-12: *every evidence view/export* must be audited. The audit middleware logs only POST/PATCH/DELETE, so recording downloads (GET) are **not** audited. | Not changed yet (audit milestone). Fix: also audit GET `/students/recordings/{id}` and `/recordings/incidents/{id}`. |
| 8 | Incident detection accepts uploaded files only; live camera incident detection does not exist. | Kept the recorded-video path (M1 T2 allows recorded files in the prototype). Proposed design for live mode in §8. |
| 9 | The X3D training pipeline existed (split, fine-tune, test metrics) but there were no weights, the model status was not shown, and there was no near-duplicate leakage check or standalone evaluation. | Completed in this round (§3). |

## 2. Student Verification — what was built

Flow (one camera panel, no extra buttons): *Open camera → YOLO person tracks + RetinaFace faces + ArcFace embeddings → compare with enrolled students → green/red/grey boxes → stored result → audit event.*

- **Matching rule (service layer).** VERIFIED only if the closest enrolled student is within DeepFace's ArcFace cosine-distance threshold (0.68, configurable with `CAMPUS_ARCFACE_THRESHOLD`) **and** at least `CAMPUS_ARCFACE_MARGIN` (0.05) closer than the next student. Otherwise NOT_MATCHED, without showing who was nearest. Faces that are too small, or seen while the models load, stay UNVERIFIED. Nothing is forced into a match.
- **Enrollment.** At startup a background thread loads the models and embeds each roster photo. RetinaFace must find exactly one face per photo. Students whose photo is missing, unreadable, faceless, multi-face, or shared with another student are not enrolled, and the page shows why.
- **Storage.** A result is written to the new `face_verification_results` table only after it appears on two consecutive processed frames: each verified student once per camera session (keyed by student, so a changing YOLO track ID does not prevent saving), and each Not Matched person once per session (keyed by anonymous track). The record holds the distance, threshold, box, track, model and a review status (`PENDING_REVIEW` → `CONFIRMED`/`REJECTED` by an admin, per constraint B2). Per-frame results also stay in `camera_detections`, as before.
- **Events and audit.** A new `VerificationCompleted` event is published on the existing event bus; a subscriber writes it to `audit_logs`.
- **Operator.** Sees the same annotated snapshot, read-only. Roster and results endpoints return 403 for operators and auditors.
- **Camera conflicts.** Only one camera session at a time (409 for a second one); the existing release/stop logic is kept, and history refreshes are throttled to every 5 s.
- **Real status, no simulation.** If DeepFace/TensorFlow are missing or fail, the page says "Face verification unavailable: …" and faces stay Unverified.

## 3. Incident Detection — what was built

- `training/prepare_dataset.py`: validates every video (skips unreadable or too-short files and exact duplicates). Near-duplicate videos (re-encoded copies) are grouped by a visual fingerprint so a group never spans two splits. The seeded split is saved to `datasets/incidents/split_manifest.json`.
- `training/train_incident.py`: same X3D-XS / 4-frame / 0.4 s / 160 px setup as inference. Adds random temporal position and flip for training only, AdamW, `--batch-size`, `--limit-per-class` (smoke run) and MPS fallback. Keeps the best validation macro-F1 checkpoint. Writes test accuracy, per-class precision/recall/F1 and the confusion matrix, plus `weights/x3d_fight.json` metadata.
- `training/evaluate_incident.py`: re-evaluates the saved TorchScript checkpoint on any split.
- `training/clips.py`, `training/metrics.py`: shared clip sampling and metrics (no PyTorch import, so they are unit-tested).
- `GET /incidents/model-status` and an *X3D model status* panel on the Incident page: "not trained yet", or the training date and real test metrics (with a warning for smoke-run weights).
- `X3DModel` no longer crashes if the weights exist but PyTorch cannot load them; it reports `MODEL_NOT_READY`.

**Model status: X3D trained on the student's Mac (10 December 2026).** These are the real results from `outputs/training_log.txt`.

*Dataset (RLVS, `prepare_dataset.py`):* 2000 source videos → 1985 used (992 violent / 993 normal). 13 exact duplicates were removed. One file was found under both labels (`Violence/V_504.mp4` = `NonViolence/NV_226.mp4`) and was excluded from both classes. 28 near-duplicate groups (3 violent, 25 normal) were each kept inside a single split. No unreadable videos. Split: train 694 violent / 695 normal, validation 148 / 148, test 150 / 150.

*Training:* X3D-XS, Kinetics-400 pretrained, 5 epochs, batch 4, AdamW lr 1e-4, Apple GPU (MPS), with CPU fallback for `avg_pool3d`. About 25 minutes per epoch. Train loss per epoch: 0.341, 0.179, 0.091, 0.090, 0.087. Validation macro-F1 per epoch: 0.966, 0.966, 0.980, 0.980, 0.990. The best checkpoint was epoch 5.

*Held-out test (300 videos never used for training or model selection; one centred 4-frame clip per video):*

| | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| normal | 0.955 | 0.980 | 0.967 | 150 |
| violent | 0.979 | 0.953 | 0.966 | 150 |
| **Overall** | | | **accuracy 0.967, macro-F1 0.967** | 300 |

Confusion matrix (rows actual, columns predicted; normal/violent): [[147, 3], [7, 143]]. That is 3 false alarms out of 150 normal videos and 7 missed fights out of 150 violent videos.

These figures are clip-level scores on RLVS (internet footage of the same kind as the training data). They are not a measure of the system on campus CCTV, and they are not the video-level alert rate. The upload pipeline raises an alert only after 2 consecutive violent predictions at ≥ 0.80 confidence.

## 4. Files

**New:** `server/services/student_verification/identity_model.py`, `training/clips.py`, `training/metrics.py`, `training/evaluate_incident.py`, `tests/test_student_verification.py`, `tests/test_face_verification_real.py`, `tests/test_verification_overlay.py`, `tests/test_incident_pipeline.py`, `datasets/students/students.original.csv`, `IMPLEMENTATION_REPORT.md`.

**Modified:**

| File | Change |
|---|---|
| `server/services/student_verification/service.py` | Enrollment, photo path resolution, matching rule, track confirmation, verification storage/events, single camera session; all existing methods kept. |
| `server/services/student_verification/controller.py` | Snapshot annotation with labels; `/students/roster`, `/students/verifications`; 409 for a second session. |
| `server/services/student_verification/mysql_repository.py`, `repository.py` | `face_verification_results` table (create-if-missing, layout checked at startup; the earlier version's `student_verifications` rows are listed read-only) and its insert/list queries (parameterized, transactional). |
| `server/events/event_types.py` | `VERIFICATION_COMPLETED`. |
| `server/main.py` | Gives the event bus to the student service, adds the audit subscriber, starts enrollment; `/health` reports build `campus-ai-2` and verification state. |
| `server/services/incident_detection/model.py`, `service.py`, `controller.py` | `model_status()`, safe X3D loading, `/incidents/model-status`. |
| `training/prepare_dataset.py`, `training/train_incident.py` | As in §3. |
| `frontend/src/pages/StudentVerification.jsx` | Verification overlay, results table with Confirm/Reject, roster status, throttled refresh; operator view unchanged. |
| `frontend/src/pages/IncidentDetection.jsx`, `services/incidentApi.js`, `services/studentApi.js`, `styles.css` | Model status panel, new API calls, two small CSS classes. |
| `datasets/students/students.csv` | Relative `images/…` paths (original kept). |
| `requirements.txt` | `deepface`, `tensorflow`, `tf-keras`. |
| `tests/test_api.py` | Role checks for the new endpoints. |
| `tests/test_dataset_preparation.py` | Rewritten with real synthetic videos (validation and near-duplicate grouping). |
| `README.md`, `ARCHITECTURE.md`, `.gitignore` | Documentation; keep the original CSV out of Git. |

### API changes (all new endpoints are administrator-only)

| Method | Path | Notes |
|---|---|---|
| GET | `/students/roster` | Enrollment state, threshold, per-student status (no embeddings). |
| GET | `/students/verifications` | Last 200 stored results. |
| GET | `/incidents/model-status` | `MODEL_NOT_READY` / `RUNTIME_MISSING` / `READY` + metadata. |
| POST | `/students/camera` | Response adds per-face `status`, `student_id`, `student_name`, `distance`, `threshold`, `detection_confidence`, `detector`, `track_id`, `confirmed`, plus `verified_count`, `not_matched_count`, `verification_message`, `stored_verifications`. |
| POST | `/students/recordings` | Now 409 while another camera session is active. |

### Role permissions (current)

| Capability | Administrator | Operator | Auditor |
|---|:-:|:-:|:-:|
| User management | ✓ | – | – |
| Open camera (live verification; the session is recorded) | ✓ | ✓ | – |
| Verification results, detection history, enrolled students | ✓ | ✓ | – |
| List and download camera recordings | ✓ | – | – |
| Reset passwords, manage accounts | ✓ | – | – |
| Incident upload, results, alert review, detection status | ✓ | – | – |
| Alert history (read-only) | ✓ | – | ✓ |
| Audit logs (read-only) | ✓ | – | ✓ |

**Changed at the student's request in 3.0, so the SRS/role table must be updated:** the operator now runs the camera (it was read-only), the administrator has 5 pages (Alert history added to the original 4), and the auditor has 2 pages (Audit and Alert history).

## 5. Test results

**Run here** (Linux, Python 3.13; FastAPI, argon2, TensorFlow/DeepFace, PyTorch and MySQL are not installable in this environment):

| Result | Tests |
|---|---|
| **25 passed** | 15 Student Verification unit tests (matching, ambiguity, path resolution, enrollment statuses, duplicate photo, store-once-after-two-frames, Not Matched, model unavailable, frame error, session conflict, DeepFace output parsing, missing library); 5 incident pipeline tests on a real MP4 through the real `VideoReader` (no fabricated predictions without weights; fake possible-fight → event → exactly one alert; clip spacing; metrics; model status); dataset split with real synthetic videos; 4 existing tests. |
| **1 failed (environment only)** | `test_face_localization` — this machine's OpenCV 5 build has no Haar cascade file. It passes with `opencv-python<5` on your Mac. |
| **4 skipped** | 3 opt-in real face tests; overlay test (needs FastAPI — passed here once with a throwaway stub of FastAPI, and the drawn colours were checked). |
| **Not run** | `test_api.py` (needs FastAPI + argon2), `test_mysql_optional.py` (needs MySQL). |
| **Browser test: 20/20 passed** | Production-style esbuild bundle in headless Chrome with a fake camera and a **mock** backend: admin has exactly 4 pages; one `<video>`; no input fields on the page; camera opens; overlay draws a green box at the verified face and a red box at the not-matched one; results table lists the identified student as Verified with no Confirm/Reject buttons, earlier-version records shown, roster "photo missing"; saved recording with Download after stop; one failing list does not blank the others; stop finalizes the recording and releases the camera; refresh throttling; incident page reports the untrained model; operator sees only the read-only view; auditor only Audit; no page errors. |

**Must be tested on your Mac** (not verified here): real RetinaFace/ArcFace inference and thresholds; YOLO tracking; MySQL table creation and queries; `test_api.py`; `npm run build` with Vite; live camera verification; X3D training and inference.

### Mac checklist (in this order)

```sh
cd "$HOME/Downloads/CampusAI" && source .venv/bin/activate
mysqldump -u root -p --single-transaction campus_ai > "$HOME/campus_ai-backup-$(date +%Y%m%d).sql"
ls datasets/students/images/            # hussien.jpg jaida.jpg mariam.jpg zeina.jpg
python -m pip install -r requirements.txt
python -m pytest -q                      # expect all pass; MySQL + real-face tests skip
CAMPUS_RUN_FACE_TEST=1 python -m pytest -q -s tests/test_face_verification_real.py   # send me the printed distances
export CAMPUS_DB_NAME=campus_ai CAMPUS_DB_PASSWORD=... CAMPUS_ADMIN_PASSWORD=...
python -m uvicorn server.main:app --host 127.0.0.1 --port 8001
curl -s http://127.0.0.1:8001/health     # build campus-ai-2, student_verification READY
cd frontend && npm install && npm run build && npm run dev
```

Manual camera test (consenting people only): each enrolled student in turn → green box with their own name and ID. Someone not enrolled → red Not Matched. Two people at once. Turn away / step back → no false green. Then check *Verification results* (your name, Verified) → *Audit* shows `VerificationCompleted`. Open the operator view in a private window. Stop the camera, download the recording.

Incident: follow README → *Incident training* (smoke run first), then upload held-out test videos and a non-RLVS video, and check the model panel shows your real metrics.

## 6. Known limitations

- Face verification is a prototype. The threshold comes from DeepFace's defaults, not from campus data; lighting, distance, glasses and masks change distances. One reference photo per student. No liveness/anti-spoofing (a printed photo may verify).
- Results are about one per second and the boxes lag the live video by up to ~1 s; the operator view is snapshots, not video.
- The event bus is in memory: events can be lost on a crash (unchanged design).
- TensorFlow (DeepFace) and PyTorch (YOLO/X3D) run in one process; expect about 1.5–2 GB RAM and a slower first start.
- X3D: trained and tested on RLVS only (test accuracy 0.967, §3). RLVS is public internet footage, so accuracy is expected to drop on campus cameras (risk R3). The model distinguishes only violent from normal and cannot name an incident type. RLVS "non-violence" includes sports, so contact sports may cause false alarms. Near-duplicate grouping is coarse and is not a guarantee against all leakage.
- Unchanged gaps: FR-06 escalation, retention, encryption at rest, GET download auditing, supervisor role, live incident mode, Docker.

## 7. Draft ADR for the identity decision (M1 said "Student ID card")

**ADR-010: Verify students against the enrolled reference roster** — *Context:* M1 assumed an ID card would supply the claimed identity; the prototype must not use typed IDs, QR codes or manual photo selection. *Decision:* during an administrator camera session each detected face is compared with every enrolled reference photo (ArcFace cosine distance); a face is verified only within the threshold and with a clear margin over the next student; everyone else is shown as Not Matched or Unverified and stays anonymous; a match is final, with no manual review step (this replaces M1 constraint B2, "identity results require human review"). *Consequences:* + no extra hardware or interaction; − this is matching against a small, consented roster rather than strict 1:1 verification, so the roster must stay limited to authorized, consenting students (B2), and the false-match rate grows with roster size.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| Health shows `student_verification: MODEL_UNAVAILABLE` | `python -m pip install -r requirements.txt` in Python 3.12; the roster panel shows the import error. |
| `OMP: Error #15 … libomp already initialized` | Only if this exact error appears: `export KMP_DUPLICATE_LIB_OK=TRUE` before starting Uvicorn. |
| Weights download again | DeepFace uses `$DEEPFACE_HOME/.deepface/weights`; unset `DEEPFACE_HOME` or point it at your home folder. |
| Everyone is Not Matched | Face the camera at ~0.5–1.5 m in good light; run the real-face test and compare distances; retake the reference photo. Raising `CAMPUS_ARCFACE_THRESHOLD` increases false matches. |
| Roster shows *Reference photo missing* / *No face found* | Check the file name in `datasets/students/images/`, and that the photo has one clear frontal face. |
| "Another camera session is already active" | Stop the camera in the other tab, or wait 10 s after closing it. |
| X3D training fails on MPS | `python -m training.train_incident --device cpu …` |
| `Could not export Python function call 'SwishFunction'` | Fixed in 2.8 (Swish is replaced by the identical `nn.SiLU`). |
| `CERTIFICATE_VERIFY_FAILED` when training downloads `X3D_XS.pyth` (python.org Python on macOS) | Run `open "/Applications/Python 3.12/Install Certificates.command"` once. |
| `No module named 'torchvision.transforms.functional_tensor'` while training | Keep the pinned versions in `requirements-training.txt` (torch 2.5.1 / torchvision 0.20.1) and import only `pytorchvideo.models.hub` (as the script does). |

## 9. Next milestones

1. Your Mac results for §5 (send any failures and the printed distances).
2. X3D training + real inference test on RLVS.
3. Alert Management: FR-06 60-second re-alert, alert footage link.
4. Permission review, plus auditing of GET downloads (FR-12 / QAS-3).
5. Optional live incident mode: the browser sends a second small frame stream at 2.5 fps (0.4 s, same as training) to the incident service while the camera runs, only when the model status is READY.
6. Docker (3 containers), `.env.example`, database export/import and validation, final regression tests.
