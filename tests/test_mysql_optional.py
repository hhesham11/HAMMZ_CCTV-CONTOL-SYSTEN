"""Opt-in real DB smoke test; use a disposable database, never campus_ai."""
import os, pytest
from uuid import uuid4
from pathlib import Path
from server.services.user_management.repository import UserRepository
from server.services.video_processing.repository import ResultRepository
from server.services.user_management.service import UserService
from server.services.student_verification import mysql_repository as camera
from server.database import connection

@pytest.mark.skipif(os.getenv('CAMPUS_RUN_MYSQL_TEST')!='1',reason='Requires disposable MySQL test database')
def test_real_database_roundtrip():
    assert os.environ.get('CAMPUS_DB_NAME')=='campus_ai_test','Use a disposable campus_ai_test database'
    users=UserService(UserRepository()); username='test-'+uuid4().hex[:12]
    rid=str(uuid4()); repo=ResultRepository(Path('videos')); repo.initialize();camera.initialize(None)
    try:
        users.create(username,'local-test-pass-123','administrator')
        assert UserService(UserRepository()).login(username,'local-test-pass-123')
        repo.save(rid,{'samples':[]}); assert repo.find(rid)=={'samples':[]}
        camera.start_recording(rid,username,'video/webm');camera.chunk(rid,username,0,b'test-blob');camera.stop(rid,username)
        assert b''.join(camera.footage(rid))==b'test-blob'
    finally:
        with connection() as c:
            c.execute('DELETE FROM camera_recording_chunks WHERE recording_id=%s',(rid,))
            c.execute('DELETE FROM camera_recordings WHERE id=%s',(rid,))
            c.execute('DELETE FROM analysis_results WHERE video_id=%s',(rid,))
            c.execute('DELETE FROM users WHERE username=%s',(username,))
