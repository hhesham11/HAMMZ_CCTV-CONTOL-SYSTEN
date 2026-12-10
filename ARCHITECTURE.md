# Campus AI — code communication guide

## Five architectural styles, one system

| Style | Grouping | Concrete code | Communication |
|---|---|---|---|
| Service-based | Functional features | `server/services/` | Python method calls through service interfaces |
| Layered | Responsibilities within a feature | `controller.py`, `service.py`, `model.py`, `repository.py` | Controller → business service → model/repository |
| Client–server | Browser vs backend | `frontend/`, `server/` | HTTP REST, JSON, multipart video/frame uploads, bearer sessions |
| Event-driven | Producer vs subscriber | `server/events/` | Asynchronous queue, `publish`/`subscribe` |
| Pipe-and-filter | Steps of the video pipeline | `video_processing/service.py` `VideoService.process` | Each frame flows: read → detect people → sample every 0.4 s → classify behavior → save |

The six original feature services remain. Every source file starts with a short comment naming its service, its layer and the architecture style it applies; methods that other code calls have a `Called by:` comment. An additional small `audit_logging` service provides a read-only audit interface, business service, and repository. `server/database.py` is a shared connection factory, not another feature. One FastAPI process contains the logical services; they are not independently deployed microservices.

## Composition root

`server/main.py` constructs repositories and service interfaces, registers routers, and defines `lifespan()`. Lifespan initializes database tables, imports the student roster, initializes the user/alert/audit services and event bus. `build_video_service()` creates a fresh PersonService and IncidentService per video (so tracking/alert streak state does not leak between different clips). `StudentService` creates a tracking service for each recording. A shared MySQL database is used through repositories only.

## A. Login and roles

```text
Login.jsx → AuthContext.signIn → authApi.login → api()
  HTTP POST /auth/login → user_management/controller.login
  → UserService.login → UserRepository.all → MySQL users
  → Argon2 password check → expiring opaque token + user role
  → App.Workspace and Navbar show only permitted pages
```

`permissions.current_user` resolves tokens through `UserService.current`; `require_roles` returns the role-check dependency. Each protected API checks the current active account. UI hiding alone is not relied upon.

## B. Camera, detections and student verification

```text
StudentVerification.CameraPage.start (administrator or operator) → getUserMedia (browser)
  → studentApi.startRecording → POST /students/recordings
  → StudentService.start_recording (one active camera session) → StudentRepository → MySQL
MediaRecorder.ondataavailable → studentApi.saveChunk
  → POST /students/recordings/{rid}/chunks → StudentService.save_chunk
  → StudentRepository.chunk → ordered MySQL BLOB rows
Snapshot timer (1/s) → studentApi.publishCamera → POST /students/camera
  → StudentService.record_detection → StudentService.detect
  → PersonService.detect → YoloModel.predict (YOLO + ByteTrack)          anonymous person tracks
  → StudentService.verify_faces → IdentityModel.faces                    RetinaFace boxes + ArcFace embeddings
  → match_face(embedding, enrolled gallery, threshold, margin)           VERIFIED / NOT_MATCHED / UNVERIFIED
  → StudentService.confirm_and_store (2 consecutive identical results per track)
       → StudentRepository.verification → MySQL face_verification_results
       → EventBus.publish(VerificationCompleted) → AuditService.record
  → StudentRepository.detection → MySQL camera_detections → JSON → React canvas overlay
Startup: lifespan → StudentService.import_csv → StudentService.start_enrollment (background thread)
  → resolve_photo → IdentityModel.faces(reference photo) → in-memory gallery (exactly one face per photo)
```

Layering inside `student_verification/`: `controller.py` (HTTP, validation, role checks: camera for administrator and operator, recordings list/download for administrator), `service.py` (enrollment, matching rules, track confirmation, sessions), `identity_model.py` and `model.py` (RetinaFace/ArcFace adapter through DeepFace; OpenCV Haar fallback boxes while the models load), `repository.py`/`mysql_repository.py` (SQL). The matching rule is business logic, not model code: a face is VERIFIED only if the closest enrolled student is within the ArcFace cosine-distance threshold and at least `margin` closer than the runner-up; otherwise NOT_MATCHED without revealing the nearest identity. Faces are attached to YOLO tracks by the face centre, so stored results carry an anonymous track ID rather than a new identity.

## C. Incident analysis and events

```text
IncidentDetection.jsx → VideoUpload.jsx → api.upload → POST /analyze
  → video_processing/controller.analyze → VideoService.analyze_upload
  → ResultRepository.archive (video BLOBs)
  → VideoService.process → VideoReader.read (OpenCV frames)
  → PersonService.detect(frame) and IncidentService.detect(frames,...)
  → X3DModel.predict → normal / possible_fight / MODEL_NOT_READY
  → PersonService.save_results + IncidentService.save_results
  → respective repositories → MySQL
```

Actual communication in `video_processing/service.py`:

```python
persons = self.person.detect(frame)
activity = self.incident.detect(list(frames), video_id, round(timestamp, 3), persons['person_count'])
```

Event-driven communication in `incident_detection/service.py`:

```python
self.bus.publish(INCIDENT_DETECTED, {'video_id': video_id,
    'timestamp_seconds': timestamp, 'person_count': person_count, **result})
```

Registration in `server/main.py`:

```python
app.state.bus.subscribe(INCIDENT_DETECTED, app.state.alerts.create_alert)
```

`EventBus.publish` enqueues a dictionary. Its worker thread runs subscriber functions. `AlertService.create_alert` persists a pending-review alert through `AlertRepository.save`. An additional subscriber records the event in audit logs. `VideoService.process` drains the queue before constructing the HTTP result, so alerts can be returned with the result. `App.jsx` also polls `/alerts` every two seconds; new alert IDs trigger the red popup. Alerts and reviews appear on the incident page, not a fifth navigation page. The queue is in memory, not durable: a crash or subscriber failure can lose a notification. Do not claim exactly-once delivery.

Model status: `GET /incidents/model-status` → `IncidentService.model_status` → `incident_detection.model.model_status(weights/x3d_fight.pt)` reports `MODEL_NOT_READY` (no weights), `RUNTIME_MISSING` (weights but no PyTorch) or `READY`, plus the training metadata and held-out test metrics written by `training/train_incident.py`. The Incident detection page displays this instead of implying a trained model.

## D. User management and audit

```text
UserManagement.jsx → userApi.js → /users POST or PATCH
  → controller → UserService.create/update → UserRepository.save_all → MySQL
Audit HTTP middleware → AuditService.record → AuditRepository.append
Login controller → AuditService.record (success or failure)
Audit.jsx → /audit/logs GET → AuditService.history → AuditRepository.all
AlertHistory.jsx → incidentApi.alerts → /alerts GET (auditor, administrator) → AlertService.all
```

The middleware records account changes, camera start/stop, analysis requests and alert reviews with actor, action and status code. Login has a separate audit entry. Frame/chunk requests are deliberately excluded to avoid log flooding. It is not a comprehensive tamper-proof audit system.

## Database mapping

- `users`: authorized accounts with Argon2 hashes and roles.
- `student_roster`: backend CSV records imported at startup (reference roster).
- `camera_recordings`, `camera_recording_chunks`, `camera_detections`: timestamps, recording metadata, binary footage and per-frame detections (persons, faces and their verification status).
- `face_verification_results` (new in campus-ai-2): confirmed verification results — status, student ID/name at the time, cosine distance, threshold, face box and anonymous track. A match is final; there is no manual review step. No foreign key to `student_roster`, because the roster is re-imported (delete + insert) at startup. Startup refuses to run if a table with this name exists with different columns.
- `student_verifications`: created by an earlier project version (columns `suggestion`, `actor`, `reviewer`…). Not written by this version; its rows are listed read-only on the Student verification page.
- `incident_recordings`, `incident_recording_chunks`: uploaded video metadata and binary footage.
- `analysis_results`: results keyed by service kind and video ID (person, incident, combined). JSON column holds prediction sequences, rather than one relational row per frame.
- `alerts`: pending/reviewed incident events, keyed by alert ID, JSON payload.
- `audit_logs`: actor, action, time and status.

Repositories isolate SQL and connections. Some table payloads use MySQL JSON to keep the student prototype simple.

## Discussion questions

- Why service-based? Features have independent responsibilities and public methods; new features can be added without moving unrelated AI code.
- How is layered different? Service-based groups by *feature*, layered groups by *responsibility within a feature*.
- Why a repository? It isolates database operations from business logic and permits test substitutes.
- How does React communicate? `api.js` uses `fetch()` to send HTTP with bearer authorization; FastAPI validates inputs and returns JSON or streams binary downloads.
- Why events? Incident detection does not need to know which services react to an incident. The bus distributes the event to independent handlers.
- Why not microservices? One workstation is sufficient for the prototype. Logical separation is distinct from independent deployments.
- What if a model is missing? The X3D adapter explicitly returns MODEL_NOT_READY. It never fabricates predictions. YOLO requires local/downloadable weights.
- Why can models change? Business services call stable model methods (`predict`), not model-specific internals.
- How do roles work? Server dependencies check a live session and active role on every protected endpoint.
- How does verification work without an ID card? The enrolled reference photos are the identity context: each face is compared with every enrolled student, and only a clear match within the ArcFace threshold is shown as verified. Everyone else is Not Matched or Unverified, and person tracks stay anonymous. A match is final, with no manual review — this changes M1 constraint B2 and should be recorded in an ADR.
- Is detection confidence the same as verification accuracy? No. RetinaFace confidence says a face is present; the ArcFace cosine distance says how similar two faces are. Neither is an accuracy measurement.

## Verification boundary

Software tests use test adapters and mock predictions. MySQL and real face-model tests are opt-in; real camera, face verification, X3D training and inference must be run on the target Mac. See IMPLEMENTATION_REPORT.md for what was and was not tested.

## Deployment with Docker (does not change the architecture)

`docker-compose.yml` runs three containers: `frontend` (the React client, built by Vite and served by nginx), `backend` (one FastAPI process containing all seven logical services, the event bus and the video pipeline — exactly the code above) and `db` (MySQL). Client–server communication is still HTTP from the browser to the backend's published port 8001; the backend reaches MySQL through the Compose network host name `db`. Services are not split into separate containers, so this remains a service-based architecture, not microservices. Datasets, weights, outputs and the database are volumes, so containers can be rebuilt without losing data. See DOCKER.md.

Role view: the operator's Student verification page reuses the same read-only panels as the administrator's (`ResultsPanel`, `HistoryPanel`, `RosterPanel` in `StudentVerification.jsx`), backed by `GET /students/history|verifications|roster` which allow `operator`; camera control and recordings remain `admin` only.
