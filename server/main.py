# Composition root: builds the 7 services, connects them and starts the FastAPI server.
# Client–Server: this is the server; the React app in frontend/ is the client.
# Service-Based: each folder in server/services is one service; all run in this one process (one container).
# Event-Driven: the subscriptions in lifespan() connect event publishers to their subscribers (server/events).
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from server.config import ROOT, DATA, WEIGHTS, OUTPUT
from server.events.event_bus import EventBus
from server.events.event_types import INCIDENT_DETECTED, VERIFICATION_COMPLETED, ALERT_ESCALATED
from server.services.person_detection.model import YoloModel
from server.services.person_detection.service import PersonService
from server.services.person_detection.repository import PersonRepository
from server.services.person_detection.controller import router_for as person_router
from server.services.incident_detection.model import X3DModel
from server.services.incident_detection.service import IncidentService
from server.services.incident_detection.repository import IncidentRepository
from server.services.incident_detection.controller import router_for as incident_router
from server.services.alert_management.service import AlertService
from server.services.alert_management.repository import AlertRepository
from server.services.alert_management.controller import router as alert_router
from server.services.video_processing.video_reader import VideoReader
from server.services.video_processing.evidence import EvidenceClipper
from server.services.video_processing.service import VideoService
from server.services.video_processing.repository import ResultRepository
from server.services.video_processing.controller import router_for as video_router
from server.services.student_verification.repository import StudentRepository
from server.services.student_verification.service import StudentService
from server.services.student_verification.controller import router_for as student_router
from server.services.user_management.repository import UserRepository
from server.services.user_management.service import UserService
from server.services.user_management.controller import router as user_router
from server.services.audit_logging.repository import AuditRepository
from server.services.audit_logging.service import AuditService
from server.services.audit_logging.controller import router as audit_router
from fastapi import Request
from starlette.concurrency import run_in_threadpool
import logging

@asynccontextmanager
async def lifespan(app):
    ResultRepository.initialize()
    student_service.repository.initialize(None)
    app.state.audit = AuditService(AuditRepository())
    roster_file = DATA / 'students' / 'students.csv'
    if roster_file.exists():
        try:
            student_service.import_csv(roster_file.read_bytes())
        except (ValueError, UnicodeError, OSError) as exc:
            raise RuntimeError(f'Invalid student roster {roster_file}: {exc}') from exc
    storage = ROOT / 'storage'; storage.mkdir(exist_ok=True)
    app.state.users = UserService(UserRepository(storage/'users.json'))
    if not app.state.users.list_users():
        password = os.environ.get('CAMPUS_ADMIN_PASSWORD','')
        if len(password)<10: raise RuntimeError('Set CAMPUS_ADMIN_PASSWORD (10+ characters) before first startup')
        app.state.users.create('admin', password, 'administrator')
    # Event-Driven wiring: which subscriber handles which event.
    app.state.bus = EventBus()
    app.state.alerts = AlertService(AlertRepository(storage/'alerts.json'), bus=app.state.bus)
    app.state.bus.subscribe(INCIDENT_DETECTED, app.state.alerts.create_alert)
    app.state.bus.subscribe(INCIDENT_DETECTED, lambda e: app.state.audit.record('system','IncidentDetected '+e['video_id'],'EVENT'))
    # FR-06: escalations are recorded by Audit Logging and shown on the administrator's dashboard.
    app.state.bus.subscribe(ALERT_ESCALATED, lambda e: app.state.audit.record('system', f"AlertEscalated {e['alert_id'][:8]} not reviewed in time", 'EVENT'))
    app.state.alerts.start_watchdog()
    student_service.bus = app.state.bus
    app.state.bus.subscribe(VERIFICATION_COMPLETED, lambda e: app.state.audit.record(
        e['actor'], f"VerificationCompleted {e['status']} student={e.get('student_id') or '-'} track={e.get('track_id')} recording={e['recording_id'][:8]}", 'EVENT'))
    student_service.start_enrollment()  # loads RetinaFace/ArcFace and embeds roster photos in the background
    try: yield
    finally:
        app.state.alerts.stop_watchdog()
        app.state.bus.close()

app = FastAPI(title='Campus AI', lifespan=lifespan)
CORS_ORIGINS = [o.strip() for o in os.getenv('CAMPUS_CORS_ORIGINS', 'http://localhost:5175,http://127.0.0.1:5175').split(',') if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=['GET','POST','PATCH'], allow_headers=['Authorization','Content-Type'])
repository = ResultRepository(OUTPUT/'videos')
person_repository = PersonRepository(OUTPUT/'persons')
incident_repository = IncidentRepository(OUTPUT/'incidents')

# Called by: video_processing/controller.py for every upload (fresh models for each video).
def build_video_service():
    person = PersonService(YoloModel(WEIGHTS / 'yolov8n.pt'), person_repository)  # downloaded into weights/ once if missing
    incident = IncidentService(X3DModel(WEIGHTS/'x3d_fight.pt'), app.state.bus, incident_repository)
    return VideoService(VideoReader(), person, incident, app.state.alerts, app.state.bus, repository, EvidenceClipper())

app.include_router(video_router(build_video_service, VideoService(None,None,None,None,None,repository)))
app.include_router(person_router(PersonService(repository=person_repository)))
app.include_router(incident_router(IncidentService(repository=incident_repository)))
student_service = StudentService(StudentRepository(DATA/'students'/'records.json'))
app.include_router(student_router(student_service))
app.include_router(user_router)
app.include_router(alert_router)
app.include_router(audit_router)

# Audit Logging for every change request (POST/PATCH/DELETE) in any service, every evidence download (FR-12)
# and every refused request (401/403, QAS-3). Frequent camera frames/chunks and logins (logged by their controller) are skipped.
@app.middleware('http')
async def audit_mutations(request: Request, call_next):
    actor='anonymous'
    auth=request.headers.get('authorization','')
    if auth.startswith('Bearer ') and hasattr(request.app.state,'users'):
        user=await run_in_threadpool(request.app.state.users.current,auth[7:])
        if user: actor=user['username']
    response=await call_next(request)
    path=request.url.path
    frequent = path.endswith('/chunks') or path in ('/students/camera','/auth/login')
    change = request.method in ('POST','PATCH','DELETE')
    evidence = request.method == 'GET' and (path.startswith('/recordings/') or path.startswith('/students/recordings/'))
    refused = response.status_code in (401, 403)
    if (change or evidence or refused) and not frequent:
        try:
            await run_in_threadpool(request.app.state.audit.record,actor,request.method+' '+path,str(response.status_code))
        except Exception: logging.exception('Audit write failed')
    return response

@app.get('/health')
def health(): return {'status':'ok','build':'campus-ai-2','incident_weights_available':(WEIGHTS/'x3d_fight.pt').exists(),'student_verification':student_service.enrollment_state}
