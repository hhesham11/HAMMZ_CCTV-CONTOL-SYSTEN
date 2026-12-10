"""Student Verification business logic, tested with explicit fake models and repositories.

These tests check the service rules (matching, enrollment, persistence, sessions). They do
NOT exercise real RetinaFace/ArcFace inference; see test_face_verification_real.py for that.
"""
import json, sys, types
import cv2
import numpy as np
import pytest
from server.services.student_verification import service as sv
from server.services.student_verification.service import StudentService, match_face, resolve_photo, owner_track
from server.services.student_verification.identity_model import IdentityModel, cosine_distance
from server.services.person_detection.service import PersonService
from server.events.event_types import VERIFICATION_COMPLETED

def unit(*values):
    v = np.zeros(8, dtype=np.float32); v[:len(values)] = values; return v / np.linalg.norm(v)

GALLERY = {'s1': {'student_name': 'hussien hesham', 'embedding': unit(1, 0)},
           's2': {'student_name': 'mariam wael', 'embedding': unit(0, 1)}}

def test_match_within_threshold_is_verified():
    status, sid, distance = match_face(unit(1, 0.05), GALLERY, threshold=0.68, margin=0.05)
    assert (status, sid) == ('VERIFIED', 's1') and distance < 0.01

def test_far_face_is_not_matched_and_identity_hidden():
    status, sid, distance = match_face(unit(0, 0, 1), GALLERY, 0.68, 0.05)
    assert (status, sid) == ('NOT_MATCHED', None) and distance > 0.68

def test_ambiguous_face_is_not_forced_into_a_match():
    # Equally close to both students and inside the threshold: must not verify either.
    status, sid, _ = match_face(unit(1, 1), GALLERY, 0.68, 0.05)
    assert (status, sid) == ('NOT_MATCHED', None)

def test_cosine_distance_handles_zero_vector():
    assert cosine_distance(np.zeros(4), unit(1)) == 1.0

def test_resolve_photo_paths(tmp_path):
    images = tmp_path / 'images'; images.mkdir()
    for name in ('hussien', 'jaida', 'mariam'): (images / f'{name}.jpg').write_bytes(b'x')
    assert resolve_photo('images/mariam.jpg', 'mariam wael', tmp_path).name == 'mariam.jpg'
    assert resolve_photo('/Users/macbook/Downloads/missing.jpg', 'hussien hesham', tmp_path).name == 'hussien.jpg'
    assert resolve_photo('/nowhere/PHOTO.jpg', 'jaidaa magdy', tmp_path).name == 'jaida.jpg'
    assert resolve_photo('/nowhere/PHOTO.jpg', 'zeina mohamed', tmp_path) is None
    (images / 'jaid.jpg').write_bytes(b'x')  # two prefix candidates -> ambiguous -> no guess
    assert resolve_photo('/nowhere/PHOTO.jpg', 'jaidaa magdy', tmp_path) is None

def test_owner_track_uses_containing_person():
    persons = [{'bbox': [0, 0, 300, 300], 'track_id': 1}, {'bbox': [100, 100, 200, 200], 'track_id': 2}]
    assert owner_track([120, 120, 160, 160], persons) == 2
    assert owner_track([400, 400, 420, 420], persons) is None

class FakeIdentity:
    """Embeds by the image's mean colour so tests control which face matches whom."""
    available, error = True, None
    def __init__(self, faces_per_image=None): self.faces_per_image = faces_per_image or {}
    def describe(self): return {'model': 'ArcFace', 'detector': 'retinaface', 'metric': 'cosine'}
    def faces(self, image):
        key = int(image[0, 0, 0])
        count = self.faces_per_image.get(key, 1)
        return [{'bbox': [10 + 60 * i, 10, 60 + 60 * i, 70], 'detection_confidence': 0.99, 'comparable': True,
                 'embedding': unit(*([0] * (key % 5)), 1)} for i in range(count)]

class FakeRepository:
    def __init__(self): self.verifications_saved = []; self.detections = []; self.started = []; self.stopped = []
    def initialize(self, rows): pass
    def check(self, rid, owner): pass
    def start_recording(self, rid, owner, mime): self.started.append(rid)
    def stop(self, rid, owner): self.stopped.append(rid)
    def chunk(self, *a): pass
    def detection(self, rid, owner, result): json.dumps(result); self.detections.append(result)
    def verification(self, rid, owner, record): self.verifications_saved.append(record); return len(self.verifications_saved)

class FakeBus:
    def __init__(self): self.events = []
    def publish(self, name, data): self.events.append((name, data))

def roster_dir(tmp_path, monkeypatch, colours):
    students = tmp_path / 'students'; (students / 'images').mkdir(parents=True)
    for name, value in colours.items():
        if value is not None: cv2.imwrite(str(students / 'images' / f'{name}.jpg'), np.full((80, 80, 3), value, np.uint8))
    monkeypatch.setattr(sv, 'DATA', tmp_path)
    return students

def test_enrollment_statuses(tmp_path, monkeypatch):
    roster_dir(tmp_path, monkeypatch, {'hussien': 1, 'mariam': 2, 'zeina': 3})
    service = StudentService(FakeRepository(), identity=FakeIdentity({2: 0, 3: 2}))
    service.roster_rows = [('s1', 'hussien hesham', 'images/hussien.jpg'), ('s2', 'mariam wael', 'images/mariam.jpg'),
                           ('s3', 'zeina mohamed', 'images/zeina.jpg'), ('s4', 'jaidaa magdy', 'images/jaida.jpg')]
    service.enroll()
    status = {s['student_id']: s['status'] for s in service.roster()['students']}
    assert status == {'s1': 'ENROLLED', 's2': 'NO_FACE', 's3': 'MULTIPLE_FACES', 's4': 'PHOTO_MISSING'}
    assert service.enrollment_state == 'READY' and list(service.gallery) == ['s1']
    assert 'embedding' not in json.dumps(service.roster())

def test_same_photo_for_two_students_is_rejected(tmp_path, monkeypatch):
    roster_dir(tmp_path, monkeypatch, {'shared': 1})
    service = StudentService(FakeRepository(), identity=FakeIdentity())
    service.roster_rows = [('s1', 'a b', 'images/shared.jpg'), ('s2', 'c d', 'images/shared.jpg')]
    service.enroll()
    assert {s['status'] for s in service.roster()['students']} == {'DUPLICATE_PHOTO'} and not service.gallery

def make_ready_service(tmp_path, monkeypatch):
    roster_dir(tmp_path, monkeypatch, {'hussien': 1, 'mariam': 2})
    repo, bus = FakeRepository(), FakeBus()
    service = StudentService(repo, identity=FakeIdentity(), bus=bus)
    service.roster_rows = [('s1', 'hussien hesham', 'images/hussien.jpg'), ('s2', 'mariam wael', 'images/mariam.jpg')]
    service.enroll()
    class Persons:
        def predict(self, frame): return [{'bbox': [0, 0, 79, 79], 'track_id': 7, 'confidence': 0.9}]
    service.model, service.recording = PersonService(Persons()), 'rid-1'
    return service, repo, bus

def test_verified_result_stored_once_after_two_frames(tmp_path, monkeypatch):
    service, repo, bus = make_ready_service(tmp_path, monkeypatch)
    frame = np.full((80, 80, 3), 1, np.uint8)  # embeds like hussien's reference photo
    first = service.record_detection(frame, 'rid-1', 'admin')
    assert first['faces'][0]['status'] == 'VERIFIED' and first['faces'][0]['student_id'] == 's1'
    assert first['faces'][0]['track_id'] == 7 and first['stored_verifications'] == 0
    second = service.record_detection(frame, 'rid-1', 'admin')
    third = service.record_detection(frame, 'rid-1', 'admin')
    assert second['stored_verifications'] == 1 and third['stored_verifications'] == 0
    assert repo.verifications_saved[0]['student_name'] == 'hussien hesham'
    assert bus.events[0][0] == VERIFICATION_COMPLETED and bus.events[0][1]['actor'] == 'admin'
    assert all('embedding' not in json.dumps(d) for d in repo.detections)

def test_unknown_face_not_matched(tmp_path, monkeypatch):
    service, repo, _ = make_ready_service(tmp_path, monkeypatch)
    frame = np.full((80, 80, 3), 4, np.uint8)  # embedding unlike either reference photo
    results = [service.record_detection(frame, 'rid-1', 'admin') for _ in range(2)]
    face = results[-1]['faces'][0]
    assert face['status'] == 'NOT_MATCHED' and face['student_id'] is None and face['student_name'] is None
    assert [r['status'] for r in repo.verifications_saved] == ['NOT_MATCHED']

def test_model_unavailable_reports_real_status(tmp_path, monkeypatch):
    roster_dir(tmp_path, monkeypatch, {'hussien': 1})
    missing = types.SimpleNamespace(available=False, error='ModuleNotFoundError: No module named deepface', describe=lambda: {})
    service = StudentService(FakeRepository(), identity=missing)
    service.roster_rows = [('s1', 'hussien hesham', 'images/hussien.jpg')]
    service.enroll()
    assert service.enrollment_state == 'MODEL_UNAVAILABLE'
    assert service.roster()['students'][0]['status'] == 'MODEL_UNAVAILABLE'
    class Persons:
        def predict(self, frame): return []
    service.model, service.recording = PersonService(Persons()), 'rid'
    class Boxes:
        def predict(self, frame): return [{'bbox': [1, 1, 30, 30]}]
    service.face_detector = Boxes()
    result = service.detect(np.zeros((40, 40, 3), np.uint8), 'rid')
    assert result['faces'][0]['status'] == 'UNVERIFIED' and 'unavailable' in result['verification_message']

def test_second_camera_session_rejected_until_stopped():
    service = StudentService(FakeRepository())
    service.start_recording('a', 'admin', 'video/webm')
    with pytest.raises(ValueError): service.start_recording('b', 'admin2', 'video/webm')
    service.stop_recording('a', 'admin')
    service.start_recording('b', 'admin2', 'video/webm')

def test_identity_adapter_parses_deepface_output(monkeypatch):
    fake = types.ModuleType('deepface')
    class DeepFace:
        @staticmethod
        def represent(img_path, model_name, detector_backend, enforce_detection, align):
            assert (model_name, detector_backend, enforce_detection) == ('ArcFace', 'retinaface', False)
            return [{'embedding': [0.1] * 512, 'facial_area': {'x': 0, 'y': 0, 'w': 640, 'h': 480}, 'face_confidence': 0},
                    {'embedding': [0.2] * 512, 'facial_area': {'x': 100, 'y': 50, 'w': 120, 'h': 140}, 'face_confidence': 0.998},
                    {'embedding': [0.3] * 512, 'facial_area': {'x': 300, 'y': 60, 'w': 20, 'h': 22}, 'face_confidence': 0.95},
                    {'embedding': [0.4] * 512, 'facial_area': {'x': 400, 'y': 60, 'w': 90, 'h': 90}, 'face_confidence': 0.4}]
    fake.DeepFace = DeepFace
    monkeypatch.setitem(sys.modules, 'deepface', fake)
    faces = IdentityModel().faces(np.zeros((480, 640, 3), np.uint8))
    assert [f['bbox'] for f in faces] == [[100, 50, 220, 190], [300, 60, 320, 82]]
    assert [f['comparable'] for f in faces] == [True, False] and faces[0]['embedding'].shape == (512,)

def test_identity_adapter_reports_missing_library(monkeypatch):
    monkeypatch.setitem(sys.modules, 'deepface', None)
    model = IdentityModel()
    assert not model.available and 'deepface' in model.error.lower()

def test_model_error_on_frame_degrades_to_unverified(tmp_path, monkeypatch):
    service, repo, _ = make_ready_service(tmp_path, monkeypatch)
    def broken(frame): raise RuntimeError('tensorflow crashed')
    service.identity.faces = broken
    service.face_detector = types.SimpleNamespace(predict=lambda frame: [{'bbox': [5, 5, 40, 40]}])
    result = service.record_detection(np.zeros((80, 80, 3), np.uint8), 'rid-1', 'admin')
    assert result['faces'][0]['status'] == 'UNVERIFIED' and 'could not be checked' in result['verification_message']
    assert 'tensorflow' not in result['verification_message'] and 'RuntimeError' not in result['verification_message']  # no technical detail on screen
    assert not repo.verifications_saved

def test_verified_student_stored_even_if_tracker_id_changes(tmp_path, monkeypatch):
    service, repo, _ = make_ready_service(tmp_path, monkeypatch)
    ids = iter([1, 2, 3])
    class Jumpy:
        def predict(self, frame): return [{'bbox': [0, 0, 79, 79], 'track_id': next(ids), 'confidence': 0.9}]
    service.model = PersonService(Jumpy())
    frame = np.full((80, 80, 3), 1, np.uint8)
    stored = [service.record_detection(frame, 'rid-1', 'admin')['stored_verifications'] for _ in range(3)]
    assert stored == [0, 1, 0] and repo.verifications_saved[0]['student_id'] == 's1'

def test_streak_needs_consecutive_frames(tmp_path, monkeypatch):
    service, repo, _ = make_ready_service(tmp_path, monkeypatch)
    match, empty = np.full((80, 80, 3), 1, np.uint8), np.full((80, 80, 3), 3, np.uint8)
    service.identity.faces_per_image = {3: 0}                     # value-3 frames contain no face
    stored = [service.record_detection(f, 'rid-1', 'admin')['stored_verifications'] for f in (match, empty, match, match)]
    assert stored == [0, 0, 0, 1]

def test_history_tolerates_rows_from_older_versions(monkeypatch):
    from contextlib import contextmanager
    from datetime import datetime
    from server.services.student_verification import mysql_repository as db
    rows = [{'id': 3, 'recording_id': 'r', 'observed': datetime(2026, 12, 9, 18, 0), 'result': json.dumps({'timestamp': 'old', 'id': 99, 'persons': [{'track_id': 1}]})},
            {'id': 2, 'recording_id': None, 'observed': None, 'result': 'not json'},
            {'id': 1, 'recording_id': 'r', 'observed': datetime(2026, 12, 9), 'result': json.dumps(['legacy', 'list'])}]
    class Cursor:
        def execute(self, *a): pass
        def fetchall(self): return rows
    @contextmanager
    def fake(): yield Cursor()
    monkeypatch.setattr(db, 'connection', fake)
    out = db.history()
    assert [r['id'] for r in out] == [3, 2, 1] and out[0]['timestamp'] == '2026-12-09T18:00:00Z'
    assert out[0]['person_count'] == 1 and out[1]['persons'] == [] and out[2]['faces'] == []

class SqlCursor:
    """Fake cursor answering by SQL text; used for repository tests without MySQL."""
    def __init__(self, answers): self.answers, self.last = answers, None
    def execute(self, sql, params=None):
        self.last = next((v for k, v in self.answers.items() if k in sql), [])
        if isinstance(self.last, Exception): raise self.last
    def fetchall(self): return self.last
    def executemany(self, *a): pass

def fake_db(monkeypatch, answers):
    from contextlib import contextmanager
    from server.services.student_verification import mysql_repository as db
    cursor = SqlCursor(answers)
    @contextmanager
    def fake(): yield cursor
    monkeypatch.setattr(db, 'connection', fake)
    return db

def test_initialize_refuses_a_same_named_table_with_other_columns(monkeypatch):
    db = fake_db(monkeypatch, {'SHOW COLUMNS': [{'Field': 'id'}, {'Field': 'student_id'}]})
    with pytest.raises(RuntimeError, match='different layout'): db.initialize(None)
    db = fake_db(monkeypatch, {'SHOW COLUMNS': [{'Field': f} for f in db.VERIFICATION_COLUMNS]})
    db.initialize(None)

def test_verifications_include_earlier_version_records_read_only(monkeypatch):
    from datetime import datetime
    new = [{'id': 7, 'recording_id': 'r', 'observed': datetime(2026, 12, 9, 19), 'track_id': 1, 'status': 'VERIFIED', 'student_id': '231006798',
            'student_name': 'hussien hesham', 'distance': 0.4, 'threshold': 0.68, 'detection_confidence': 0.99, 'bbox': '[1, 2, 3, 4]',
            'model': 'ArcFace+RetinaFace', 'review_status': 'PENDING_REVIEW', 'reviewed_by': None, 'reviewed_at': None}]
    # Columns exactly as in the earlier version's student_verifications table on the Mac.
    old = [{'id': 4, 'student_id': '231005837', 'student_name': 'mariam wael', 'observed': datetime(2026, 12, 1), 'suggestion': 'POSSIBLE_MATCH',
            'distance': 0.5, 'threshold': 0.68, 'review_status': 'PENDING', 'reviewer': None, 'reviewed': None}]
    db = fake_db(monkeypatch, {'FROM face_verification_results': new, 'FROM student_verifications': old})
    out = db.verifications()
    assert [r['id'] for r in out] == [7, 'legacy-4'] and out[1]['legacy'] and out[1]['status'] == 'POSSIBLE_MATCH'
    json.dumps(out)
    db = fake_db(monkeypatch, {'FROM face_verification_results': new, 'FROM student_verifications': RuntimeError("Table doesn't exist")})
    assert [r['id'] for r in db.verifications()] == [7]

def test_storage_failure_keeps_live_detection(tmp_path, monkeypatch):
    service, repo, _ = make_ready_service(tmp_path, monkeypatch)
    def broken(*a): raise RuntimeError("1054 Unknown column 'recording_id'")
    repo.verification = broken
    frame = np.full((80, 80, 3), 1, np.uint8)
    results = [service.record_detection(frame, 'rid-1', 'admin') for _ in range(2)]
    assert results[1]['faces'][0]['status'] == 'VERIFIED' and 'Unknown column' in results[1]['storage_error']
    assert len(repo.detections) == 2   # per-frame detection history is still saved
