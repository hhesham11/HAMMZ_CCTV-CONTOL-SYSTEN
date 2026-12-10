# Student Verification service — Repository layer: SQL for the roster, camera sessions, detections and results.
# Parameterized queries only. Called by: StudentRepository (repository.py).
import json
from server.database import connection
VERIFICATION_COLUMNS={'id','recording_id','observed','track_id','status','student_id','student_name','distance','threshold',
                      'detection_confidence','bbox','model'}

def initialize(records):
    with connection() as c:
        for sql in (
            'CREATE TABLE IF NOT EXISTS student_roster (student_id VARCHAR(128) PRIMARY KEY, student_name VARCHAR(255) NOT NULL, image_path TEXT NOT NULL)',
            'CREATE TABLE IF NOT EXISTS camera_recordings (id CHAR(36) PRIMARY KEY, owner VARCHAR(255) NOT NULL, mime VARCHAR(128) NOT NULL, started TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6), ended TIMESTAMP(6) NULL)',
            'CREATE TABLE IF NOT EXISTS camera_recording_chunks (recording_id CHAR(36), seq INT UNSIGNED, footage LONGBLOB NOT NULL, PRIMARY KEY(recording_id,seq), FOREIGN KEY(recording_id) REFERENCES camera_recordings(id))',
            'CREATE TABLE IF NOT EXISTS camera_detections (id BIGINT AUTO_INCREMENT PRIMARY KEY, recording_id CHAR(36), observed TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6), result JSON NOT NULL, FOREIGN KEY(recording_id) REFERENCES camera_recordings(id))',
            # Added for RetinaFace + ArcFace verification. New table only; no existing table is altered.
            # (An earlier project version created `student_verifications` with other columns; it is left untouched.)
            # No foreign key to student_roster because the roster is re-imported (DELETE + INSERT) at startup;
            # the student name is kept as recorded at verification time.
            'CREATE TABLE IF NOT EXISTS face_verification_results (id BIGINT AUTO_INCREMENT PRIMARY KEY, recording_id CHAR(36) NOT NULL, '
            'observed TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), track_id INT NULL, status VARCHAR(16) NOT NULL, '
            'student_id VARCHAR(128) NULL, student_name VARCHAR(255) NULL, distance DOUBLE NULL, threshold DOUBLE NOT NULL, '
            'detection_confidence DOUBLE NULL, bbox JSON NOT NULL, model VARCHAR(64) NOT NULL, '
            'INDEX idx_face_verification_results_observed (observed), '
            'CONSTRAINT fk_face_verification_results_recording FOREIGN KEY(recording_id) REFERENCES camera_recordings(id), '
            "CONSTRAINT chk_face_verification_results_status CHECK (status IN ('VERIFIED','NOT_MATCHED')))"):
            c.execute(sql)
        c.execute('SHOW COLUMNS FROM face_verification_results')
        missing=VERIFICATION_COLUMNS-{r['Field'] for r in c.fetchall()}
        if missing:
            raise RuntimeError(f'Table face_verification_results exists with a different layout (missing {sorted(missing)}); '
                               'rename that table or restore it from backup, then restart.')
        if records is not None:
            c.execute('DELETE FROM student_roster')
            if records: c.executemany('INSERT INTO student_roster VALUES (%s,%s,%s)',records)

def start_recording(rid, owner, mime):
    with connection() as c: c.execute('INSERT INTO camera_recordings(id,owner,mime) VALUES (%s,%s,%s)',(rid,owner,mime))

def check(c,rid,owner):
    c.execute('SELECT id FROM camera_recordings WHERE id=%s AND owner=%s AND ended IS NULL FOR UPDATE',(rid,owner))
    if not c.fetchone(): raise ValueError('Recording not active')

def chunk(rid,owner,seq,raw):
    with connection() as c:
        check(c,rid,owner)
        c.execute('INSERT INTO camera_recording_chunks VALUES (%s,%s,%s)',(rid,seq,raw))

def detection(rid,owner,result):
    with connection() as c:
        check(c,rid,owner)
        c.execute('INSERT INTO camera_detections(recording_id,result) VALUES (%s,%s)',(rid,json.dumps(result)))

def verification(rid,owner,record):
    with connection() as c:
        check(c,rid,owner)
        c.execute('INSERT INTO face_verification_results(recording_id,track_id,status,student_id,student_name,distance,threshold,detection_confidence,bbox,model) '
                  'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                  (rid,record['track_id'],record['status'],record['student_id'],record['student_name'],record['distance'],
                   record['threshold'],record['detection_confidence'],json.dumps(record['bbox']),record['model']))
        return c.lastrowid

def _iso(value): return value.isoformat()+'Z' if value else None

def verifications():
    """Last 200 results, plus read-only records from the earlier version's `student_verifications` table."""
    with connection() as c:
        c.execute('SELECT id,recording_id,observed,track_id,status,student_id,student_name,distance,threshold,detection_confidence,bbox,model '
                  'FROM face_verification_results ORDER BY id DESC LIMIT 200')
        rows=[dict(r,observed=_iso(r['observed']),bbox=json.loads(r['bbox']) if r['bbox'] else None) for r in c.fetchall()]
        try:
            c.execute('SELECT id,student_id,student_name,observed,suggestion,distance,threshold '
                      'FROM student_verifications ORDER BY id DESC LIMIT 200')
            legacy=c.fetchall()
        except Exception:  # table absent or a different layout: nothing to show
            legacy=[]
    return rows+[{'id':f"legacy-{r['id']}",'legacy':True,'recording_id':None,'observed':_iso(r['observed']),'track_id':None,
                  'status':r['suggestion'],'student_id':r['student_id'],'student_name':r['student_name'],'distance':r['distance'],
                  'threshold':r['threshold'],'detection_confidence':None,'bbox':None,'model':None} for r in legacy]

def stop(rid,owner):
    with connection() as c: c.execute('UPDATE camera_recordings SET ended=CURRENT_TIMESTAMP(6) WHERE id=%s AND owner=%s AND ended IS NULL',(rid,owner))

def _json(raw):
    try: data=json.loads(raw) if raw else {}
    except (TypeError,ValueError): data={}
    return data if isinstance(data,dict) else {}

def history():
    """Last 200 frames. Tolerates rows written by earlier versions (other JSON shapes, NULL times)."""
    with connection() as c:
        c.execute('SELECT id,recording_id,observed,result FROM camera_detections ORDER BY id DESC LIMIT 200')
        rows=[]
        for r in c.fetchall():
            data=_json(r['result']); persons=data.get('persons') or []
            rows.append({**data,'id':r['id'],'recording_id':r['recording_id'],'timestamp':_iso(r['observed']),
                         'persons':persons,'faces':data.get('faces') or [],
                         'person_count':data.get('person_count',len(persons)),'face_count':data.get('face_count')})
        return rows


def recordings():
    with connection() as c:
        c.execute('SELECT id,owner,mime,started,ended FROM camera_recordings ORDER BY started DESC LIMIT 100')
        return [dict(r,started=_iso(r['started']),ended=_iso(r['ended'])) for r in c.fetchall()]

def recording(rid):
    with connection() as c:
        c.execute('SELECT id,mime,ended FROM camera_recordings WHERE id=%s',(rid,)); return c.fetchone()

def footage(rid):
    seq=0
    while True:
        with connection() as c:
            c.execute('SELECT footage FROM camera_recording_chunks WHERE recording_id=%s AND seq=%s',(rid,seq)); r=c.fetchone()
        if not r: return
        yield bytes(r['footage']); seq+=1
