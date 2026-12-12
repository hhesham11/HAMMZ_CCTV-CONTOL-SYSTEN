from fastapi.testclient import TestClient
from server.main import app
from server.services.user_management.service import UserService
from tests.adapters.users import UserRepository
from tests.adapters.alerts import AlertRepository
from tests.adapters.results import ResultRepository
from tests.adapters.results import ResultRepository as PersonRepository
from tests.adapters.results import ResultRepository as IncidentRepository
from server.services.person_detection.service import PersonService
from server.services.incident_detection.service import IncidentService
from server.services.video_processing.service import VideoService
from server.events.event_bus import EventBus
from server.events.event_types import INCIDENT_DETECTED
from server.services.alert_management.service import AlertService
import numpy as np

def test_auth_and_roles(tmp_path, monkeypatch):
    import server.main as main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    monkeypatch.setattr(main,'UserRepository',UserRepository)
    monkeypatch.setattr(main,'AlertRepository',AlertRepository)
    monkeypatch.setattr(main.ResultRepository,'initialize',lambda: None)
    monkeypatch.setattr(main.student_service.repository,'initialize',lambda rows: None)
    class Audit:
        def __init__(self): self.rows=[]
        def append(self,actor,action,status): self.rows.append(dict(actor=actor,action=action,status=status))
        def all(self): return self.rows
    monkeypatch.setattr(main,'AuditRepository',Audit)
    monkeypatch.setattr(main.student_service,'import_csv',lambda raw: {'imported':4})
    monkeypatch.setattr(main.student_service,'start_enrollment',lambda: 'NOT_STARTED')  # no TensorFlow load in API tests
    monkeypatch.setattr(main.student_service,'history',lambda: [])        # no MySQL in API tests
    monkeypatch.setattr(main.student_service,'verifications',lambda: [])
    monkeypatch.setenv('CAMPUS_ADMIN_PASSWORD','test-password-123')
    monkeypatch.setattr(main.repository,'recording',lambda video_id: None)  # evidence download without MySQL → 404
    monkeypatch.setattr(main.repository,'clip',lambda alert_id: None)
    with TestClient(app) as client:
        assert client.get('/users').status_code==401
        assert client.post('/analyze').status_code==401
        login=client.post('/auth/login',json={'username':'admin','password':'test-password-123'})
        assert login.status_code==200
        admin={'Authorization':'Bearer '+login.json()['token']}
        assert client.post('/users',headers=admin,json={'username':'operator1','password':'test-password-123','role':'operator'}).status_code==200
        token=client.post('/auth/login',json={'username':'operator1','password':'test-password-123'}).json()['token']
        op={'Authorization':'Bearer '+token}
        assert client.get('/users',headers=op).status_code==403
        assert client.get('/alerts',headers=op).status_code==403
        assert client.get('/students/history',headers=op).status_code==200
        assert client.get('/audit/reviews',headers=op).status_code==403
        # Operator runs the camera like the administrator; listing and downloading recordings stay administrator-only.
        assert client.get('/students/roster',headers=op).status_code==200
        assert client.get('/students/verifications',headers=op).status_code==200
        assert client.get('/students/recordings',headers=op).status_code==403
        assert client.post('/students/recordings',headers=op,data={'mime':'text/plain'}).status_code==400   # allowed role, invalid format
        assert client.get('/students/camera',headers=op).status_code in (404,405)                           # mirror view removed
        assert client.patch('/students/verifications/1',headers=admin,json={'decision':'CONFIRMED'}).status_code==404  # review endpoint removed
        assert client.get('/students/roster',headers=admin).status_code==200
        assert client.get('/health').json()['student_verification']=='NOT_STARTED'
        assert client.post('/users',headers=admin,json={'username':'auditor1','password':'test-password-123','role':'auditor'}).status_code==200
        aud={'Authorization':'Bearer '+client.post('/auth/login',json={'username':'auditor1','password':'test-password-123'}).json()['token']}
        assert client.get('/audit/reviews',headers=aud).status_code==200
        assert client.get('/audit/logs',headers=op).status_code==403
        audit=client.get('/audit/logs',headers=aud)
        assert audit.status_code==200 and any(r['action']=='LOGIN' for r in audit.json())
        assert client.post('/students/recordings',headers=aud,data={'mime':'video/webm'}).status_code==403
        assert client.get('/students/verifications',headers=aud).status_code==403
        assert client.get('/students/roster',headers=aud).status_code==403
        assert client.get('/alerts',headers=aud).status_code==200                                      # Alert history page
        assert client.patch('/alerts/x',headers=aud,json={'status':'CONFIRMED'}).status_code==403         # reviewing: admin only
        # FR-05: optional comment with the decision (max 500 characters).
        main.app.state.alerts.create_alert({'video_id':'v-1','timestamp_seconds':2.0,'label':'possible_fight','confidence':0.9,'person_count':2})
        alert_id = main.app.state.alerts.all()[-1]['alert_id']
        assert client.patch(f'/alerts/{alert_id}',headers=admin,json={'status':'DISMISSED','comment':'x'*501}).status_code==422
        reviewed = client.patch(f'/alerts/{alert_id}',headers=admin,json={'status':'DISMISSED','comment':' Sports practice '})
        assert reviewed.status_code==200 and reviewed.json()['comment']=='Sports practice'
        assert any(r.get('comment')=='Sports practice' for r in client.get('/audit/reviews',headers=aud).json())
        # QAS-3 / FR-12: refused requests and evidence downloads are written to the audit log.
        assert client.get('/recordings/incidents/00000000-0000-0000-0000-000000000000',headers=admin).status_code==404
        logs = client.get('/audit/logs',headers=aud).json()
        assert any(r['action']=='GET /users' and r['status']=='401' and r['actor']=='anonymous' for r in logs)
        assert any(r['action']=='GET /users' and r['status']=='403' and r['actor']=='operator1' for r in logs)
        assert any(r['action'].startswith('GET /recordings/incidents/') and r['actor']=='admin' for r in logs)
        # FR-03: evidence clips are administrator-only and their downloads are audited too.
        assert client.get('/recordings/clips/00000000-0000-0000-0000-000000000000',headers=op).status_code==403
        assert client.get('/recordings/clips/00000000-0000-0000-0000-000000000000',headers=admin).status_code==404
        assert any(r['action'].startswith('GET /recordings/clips/') and r['actor']=='admin' for r in client.get('/audit/logs',headers=aud).json())
        assert client.post('/analyze',headers=admin,data={'camera':'x'*61},files={'file':('a.mp4',b'1','video/mp4')}).status_code==422
        # Password reset: administrator only; old password stops working, new one works.
        assert client.patch('/users/operator1/password',headers=op,json={'password':'another-pass-123'}).status_code==403
        assert client.patch('/users/operator1/password',headers=admin,json={'password':'short'}).status_code==422
        assert client.patch('/users/operator1/password',headers=admin,json={'password':'another-pass-123'}).status_code==200
        assert client.get('/students/history',headers=op).status_code==401       # reset signs the user out
        assert client.post('/auth/login',json={'username':'operator1','password':'test-password-123'}).status_code==401
        op={'Authorization':'Bearer '+client.post('/auth/login',json={'username':'operator1','password':'another-pass-123'}).json()['token']}
        assert client.patch('/users/operator1',headers=admin,json={'role':'operator','active':False}).status_code==200
        assert client.get('/alerts',headers=op).status_code==401
        assert 'password_hash' not in client.get('/users',headers=admin).json()[0]
        # QAS-3 "detect intrusion": 5 failed logins for one username raise one warning for the administrator.
        for attempt in range(1, 6):
            assert client.post('/auth/login',json={'username':'intruder-test','password':'wrong-password'}).status_code==401
            if attempt == 4: assert client.get('/security/warnings',headers=admin).json()==[]
        warnings = client.get('/security/warnings',headers=admin).json()
        assert [(w['username'], w['failed_logins']) for w in warnings]==[('intruder-test', 5)]
        assert client.get('/security/warnings',headers=aud).status_code==403
        assert client.get('/security/warnings').status_code==401
        main.app.state.bus.drain()
        assert any(r['action'].startswith('IntrusionSuspected user=intruder-test') and r['status']=='ALERT'
                   for r in client.get('/audit/logs',headers=aud).json())

def test_pipeline_and_repositories(tmp_path):
    class Reader:
        def read(self,path):
            for i in range(7): yield i*.4,np.zeros((16,16,3),dtype=np.uint8)
    class Person:
        def predict(self,frame): return [{'bbox':[0,0,10,10],'track_id':1,'confidence':.9}]
    class Incident:
        def predict(self,frames): return {'label':'possible_fight','confidence':.95}
    bus=EventBus(); alerts=AlertService(); bus.subscribe(INCIDENT_DETECTED,alerts.create_alert)
    person=PersonService(Person(),PersonRepository(tmp_path/'people'))
    incident=IncidentService(Incident(),bus,IncidentRepository(tmp_path/'incidents'))
    try:
        service=VideoService(Reader(),person,incident,alerts,bus,ResultRepository(tmp_path/'videos'))
        result=service.process(None,'demo')
        assert result['frames_processed']==7
        assert len(result['alerts'])==1
        assert len(person.get_results('demo'))==7
        assert incident.get_results('demo')[-1]['label']=='possible_fight'
        alert=alerts.review(result['alerts'][0]['alert_id'],'DISMISSED','operator1')
        assert alert['status']=='DISMISSED'
    finally: bus.close()
