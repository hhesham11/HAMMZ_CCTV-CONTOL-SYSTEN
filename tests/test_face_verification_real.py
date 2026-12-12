"""Opt-in: REAL RetinaFace + ArcFace on the authorized reference photographs.

Run on the Mac (needs deepface/tensorflow installed and the four photos in
datasets/students/images/):

    CAMPUS_RUN_FACE_TEST=1 python -m pytest -q -s tests/test_face_verification_real.py

It checks genuine model behaviour, it does not measure accuracy:
  * every roster photo enrolls with exactly one RetinaFace face;
  * different students are NOT within the ArcFace threshold of each other;
  * a mirrored, down-scaled copy of each photo still verifies as the same student.
Distances are printed so they can be reported.
"""
import os
from pathlib import Path
import cv2
import pytest
from server.config import DATA
from server.services.student_verification.service import StudentService, match_face, resolve_photo
from server.services.student_verification.identity_model import cosine_distance

pytestmark = pytest.mark.skipif(os.getenv('CAMPUS_RUN_FACE_TEST') != '1', reason='Set CAMPUS_RUN_FACE_TEST=1 to run the real face models')

class NoDatabase:
    def initialize(self, rows): pass

@pytest.fixture(scope='module')
def service():
    s = StudentService(NoDatabase())
    s.import_csv((DATA / 'students' / 'students.csv').read_bytes())
    s.enroll()
    print('\nEnrollment:', s.enrollment_state, s.enrollment_error)
    for row in s.roster()['students']:
        print(f"  {row['student_id']} {row['student_name']:<16} {row['status']:<15} {row.get('reference_photo')} conf={row.get('detection_confidence')}")
    return s

def test_models_load_and_photos_enroll(service):
    assert service.enrollment_state == 'READY', service.enrollment_error
    assert {r['status'] for r in service.roster()['students']} == {'ENROLLED'}

def test_different_students_are_not_matched(service):
    ids, close = sorted(service.gallery), []
    print(f'\n  Distances between different students (threshold {service.threshold:.2f}; must be above it):')
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = cosine_distance(service.gallery[a]['embedding'], service.gallery[b]['embedding'])
            flag = '  <-- too close: these two could be confused' if d <= service.threshold else ''
            print(f'  {service.gallery[a]["student_name"]:<16} vs {service.gallery[b]["student_name"]:<16} {d:.3f}{flag}')
            if d <= service.threshold: close.append((a, b, round(d, 3)))
    assert not close, f'Different students within the threshold: {close}'

def test_altered_copy_verifies_as_same_student(service):
    wrong = []
    print('\n  Mirrored, down-scaled copy of each reference photo:')
    for sid, name, path in service.roster_rows:
        image = cv2.imread(str(resolve_photo(path, name)))
        faces = service.identity.faces(cv2.flip(cv2.resize(image, None, fx=0.75, fy=0.75), 1))
        if len(faces) != 1:
            print(f'  {name:<16} expected one face, found {len(faces)}'); wrong.append(sid); continue
        status, matched, d = match_face(faces[0]['embedding'], service.gallery, service.threshold, service.margin)
        print(f'  {name:<16} {status:<11} as {matched} distance {d:.3f}')
        if (status, matched) != ('VERIFIED', sid): wrong.append(sid)
    assert not wrong, f'Not verified as themselves: {wrong}'
