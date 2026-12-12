# Video Processing service — Repository layer: analysis results and uploaded footage in MySQL.
# Person Detection and Incident Detection reuse this class for their own result rows.
"""Video processing repository: owns combined results and archived video bytes."""
import json
from server.database import connection

class ResultRepository:
    def __init__(self,folder): self.kind=folder.name
    @staticmethod
    def initialize():
        with connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS analysis_results (kind VARCHAR(32),video_id VARCHAR(64),result JSON NOT NULL,created TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),PRIMARY KEY(kind,video_id))')
            c.execute('CREATE TABLE IF NOT EXISTS incident_recordings (video_id CHAR(36) PRIMARY KEY, filename VARCHAR(255), created TIMESTAMP DEFAULT CURRENT_TIMESTAMP, result JSON NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS incident_recording_chunks (video_id CHAR(36), seq INT UNSIGNED, footage LONGBLOB NOT NULL, PRIMARY KEY(video_id,seq), FOREIGN KEY(video_id) REFERENCES incident_recordings(video_id))')
            # FR-03: one short evidence clip per alert (camera, window in the video), stored in chunks like recordings.
            c.execute('CREATE TABLE IF NOT EXISTS evidence_clips (alert_id CHAR(36) PRIMARY KEY, video_id CHAR(36) NOT NULL, camera VARCHAR(60), start_s DOUBLE NOT NULL, end_s DOUBLE NOT NULL, created TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6))')
            c.execute('CREATE TABLE IF NOT EXISTS evidence_clip_chunks (alert_id CHAR(36), seq INT UNSIGNED, footage LONGBLOB NOT NULL, PRIMARY KEY(alert_id,seq), FOREIGN KEY(alert_id) REFERENCES evidence_clips(alert_id))')
    def save(self,video_id,result):
        with connection() as c:
            c.execute('INSERT INTO analysis_results(kind,video_id,result) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE result=VALUES(result)',(self.kind,video_id,json.dumps(result)))
    def find(self,video_id):
        with connection() as c:
            c.execute('SELECT result FROM analysis_results WHERE kind=%s AND video_id=%s',(self.kind,video_id)); r=c.fetchone()
            return json.loads(r['result']) if r else None
    def history(self):
        with connection() as c:
            c.execute('SELECT a.video_id,a.result,a.created,r.filename FROM analysis_results a LEFT JOIN incident_recordings r ON a.video_id=r.video_id WHERE a.kind=%s ORDER BY a.created DESC LIMIT 200',(self.kind,))
            return [{'video_id':r['video_id'],'predictions':json.loads(r['result']),'filename':r['filename'],'created_at':r['created'].isoformat()+'Z'} for r in c.fetchall()]
    def archive(self,video_id,path,filename):
        with connection() as c:
            c.execute('INSERT INTO incident_recordings(video_id,filename) VALUES (%s,%s)',(video_id,filename[:255]))
            with path.open('rb') as f:
                seq=0
                while raw:=f.read(512*1024):
                    c.execute('INSERT INTO incident_recording_chunks VALUES (%s,%s,%s)',(video_id,seq,raw)); seq+=1
    def archive_result(self,video_id,result):
        with connection() as c: c.execute('UPDATE incident_recordings SET result=%s WHERE video_id=%s',(json.dumps(result),video_id))
    def recording(self,video_id):
        with connection() as c:
            c.execute('SELECT filename FROM incident_recordings WHERE video_id=%s',(video_id,)); return c.fetchone()
    # FR-03. Called by: VideoService.process (save) and the controller GET /recordings/clips/{alert_id} (read).
    def save_clip(self,alert_id,video_id,camera,start_s,end_s,data):
        with connection() as c:  # one transaction: the clip row and all its chunks, or nothing
            c.execute('INSERT INTO evidence_clips(alert_id,video_id,camera,start_s,end_s) VALUES (%s,%s,%s,%s,%s)',(alert_id,video_id,camera,start_s,end_s))
            for seq in range(0,len(data),512*1024):
                c.execute('INSERT INTO evidence_clip_chunks VALUES (%s,%s,%s)',(alert_id,seq//(512*1024),data[seq:seq+512*1024]))
    def clip(self,alert_id):
        with connection() as c:
            c.execute('SELECT alert_id,video_id,camera,start_s,end_s FROM evidence_clips WHERE alert_id=%s',(alert_id,)); return c.fetchone()
    def clip_footage(self,alert_id):
        seq=0
        while True:
            with connection() as c:
                c.execute('SELECT footage FROM evidence_clip_chunks WHERE alert_id=%s AND seq=%s',(alert_id,seq)); row=c.fetchone()
            if not row: return
            yield bytes(row['footage']); seq+=1
    def footage(self,video_id):
        seq=0
        while True:
            with connection() as c:
                c.execute('SELECT footage FROM incident_recording_chunks WHERE video_id=%s AND seq=%s',(video_id,seq)); row=c.fetchone()
            if not row: return
            yield bytes(row['footage']); seq+=1
