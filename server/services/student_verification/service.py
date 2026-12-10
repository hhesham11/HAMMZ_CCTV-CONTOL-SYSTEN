# Student Verification service — Service layer (matching rules, camera sessions, what gets saved).
# Uses: PersonService (people in the frame), IdentityModel (faces), StudentRepository (MySQL).
# Event-Driven: confirm_and_store publishes VerificationCompleted; the Audit Logging service subscribes to it.
import csv, io, logging, os
from collections import Counter
from threading import RLock, Lock, Thread
from time import monotonic
import cv2
from server.services.student_verification import mysql_repository as db
from server.services.person_detection.model import YoloModel
from server.services.person_detection.service import PersonService
from server.events.event_types import VERIFICATION_COMPLETED
from pathlib import Path
from server.config import WEIGHTS, DATA
from .model import FaceDetector
from .identity_model import IdentityModel, cosine_distance, default_threshold

IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.bmp', '.webp'}
VERIFIED, NOT_MATCHED, UNVERIFIED = 'VERIFIED', 'NOT_MATCHED', 'UNVERIFIED'
CONFIRM_FRAMES = 2       # consecutive identical decisions before a result is stored
SESSION_TIMEOUT = 10.0   # seconds without frames/chunks before another camera session may start


# Called by: StudentService.import_csv, enroll and roster.
def resolve_photo(image_path, student_name, base=None):
    """Find a roster photograph on this machine (Mac or container) without guessing.

    Order: the CSV path as written (absolute, or relative to datasets/students); the
    same file name inside datasets/students/images; finally a single file in images/
    named after the student's first name (``hussien.jpg``), or a unique prefix of it
    (``jaida.jpg`` for "jaidaa"). Ambiguous candidates resolve to nothing.
    """
    base = Path(base or DATA / 'students')
    images = base / 'images'
    raw = Path(image_path).expanduser()
    for candidate in (raw if raw.is_absolute() else base / raw, images / raw.name):
        if candidate.is_file():
            return candidate
    first = (student_name.split() or [''])[0].lower()
    if not first or not images.is_dir():
        return None
    files = [p for p in images.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
    exact = [p for p in files if p.stem.lower() == first]
    if len(exact) == 1:
        return exact[0]
    prefix = [p for p in files if len(p.stem) >= 4 and first.startswith(p.stem.lower())]
    return prefix[0] if len(prefix) == 1 else None


# Called by: StudentService.verify_faces.
def match_face(embedding, gallery, threshold, margin):
    """Compare one face with every enrolled student; never force an uncertain match.

    VERIFIED only when the closest student is within the ArcFace threshold AND clearly
    closer than the runner-up. Otherwise NOT_MATCHED (the near-miss identity is not
    revealed). Returns (status, student_id or None, best distance).
    """
    scored = sorted((cosine_distance(embedding, ref['embedding']), sid) for sid, ref in gallery.items())
    best, sid = scored[0]
    runner_up = scored[1][0] if len(scored) > 1 else None
    if best <= threshold and (runner_up is None or runner_up - best >= margin):
        return VERIFIED, sid, best
    return NOT_MATCHED, None, best


# Called by: StudentService.verify_faces and _fallback_faces.
def owner_track(face_box, persons):
    """Anonymous YOLO track whose person box contains the face centre (smallest box wins)."""
    cx, cy = (face_box[0] + face_box[2]) / 2, (face_box[1] + face_box[3]) / 2
    inside = [p for p in persons if p['bbox'][0] <= cx <= p['bbox'][2] and p['bbox'][1] <= cy <= p['bbox'][3]]
    if not inside:
        return None
    best = min(inside, key=lambda p: (p['bbox'][2] - p['bbox'][0]) * (p['bbox'][3] - p['bbox'][1]))
    return best.get('track_id')


class StudentService:
    def __init__(self, repository, detector=None, identity=None, bus=None):
        self.repository=repository
        self.camera_lock=RLock()
        self.model=None
        self.face_detector=detector
        self.recording=None
        # Student verification (RetinaFace + ArcFace against the enrolled roster)
        self.identity=identity
        self.bus=bus
        self.model_lock=Lock()
        self.enroll_lock=Lock()
        self.roster_rows=[]
        self.gallery={}
        self.roster_status=[]
        self.enrollment_state='NOT_STARTED'
        self.enrollment_error=None
        self.threshold=None
        self.margin=float(os.getenv('CAMPUS_ARCFACE_MARGIN','0.05'))
        self.tracks={}
        self.frames={}
        self.session=None

    # Called by: server/main.py at startup (datasets/students/students.csv).
    def import_csv(self,raw):
        reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        required={'student_id','student_name','image_path'}
        if not required.issubset(reader.fieldnames or []): raise ValueError('Expected student_id,image_path,student_name')
        rows=[]; seen=set()
        for r in reader:
            sid,name,path=[(r.get(k) or '').strip() for k in ('student_id','student_name','image_path')]
            if not sid or not name or not path or sid in seen: raise ValueError('Invalid or duplicate roster row')
            if len(sid)>128 or len(name)>255: raise ValueError('Roster field too long')
            if resolve_photo(path,name) is None: logging.warning('Missing roster photograph for student record %s',sid)
            seen.add(sid); rows.append((sid,name,path))
        if not rows: raise ValueError('Empty roster')
        self.repository.initialize(rows) if self.repository else db.initialize(rows)
        with self.enroll_lock:
            self.roster_rows=rows
            if self.enrollment_state!='LOADING': self.enrollment_state='NOT_STARTED'
        return {'imported':len(rows)}

    # ---- Reference enrollment -------------------------------------------------
    # Called by: server/main.py at startup, and verify_faces if it was not started.
    def start_enrollment(self):
        """Load RetinaFace/ArcFace and embed the roster photos in the background."""
        with self.enroll_lock:
            if self.enrollment_state in ('LOADING','READY'): return self.enrollment_state
            self.enrollment_state='LOADING'
        Thread(target=self.enroll,daemon=True,name='student-enrollment').start()
        return 'LOADING'

    def enroll(self):
        try:
            with self.model_lock:
                if self.identity is None: self.identity=IdentityModel()
                identity=self.identity
                if not identity.available:
                    self._finish_enrollment('MODEL_UNAVAILABLE',{},[dict(self._roster_entry(r,None),status='MODEL_UNAVAILABLE') for r in self.roster_rows],identity.error)
                    return
                self.threshold=default_threshold()
                resolved={r[0]:resolve_photo(r[2],r[1]) for r in self.roster_rows}
                usage=Counter(p.resolve() for p in resolved.values() if p)
                gallery,status={},[]
                for row in self.roster_rows:
                    sid,name,_=row; photo=resolved[sid]; entry=self._roster_entry(row,photo)
                    if photo is None: entry.update(status='PHOTO_MISSING')
                    elif usage[photo.resolve()]>1: entry.update(status='DUPLICATE_PHOTO')
                    else:
                        image=cv2.imread(str(photo))
                        faces=identity.faces(image) if image is not None else None
                        if faces is None: entry.update(status='PHOTO_UNREADABLE')
                        elif not faces: entry.update(status='NO_FACE')
                        elif len(faces)>1: entry.update(status='MULTIPLE_FACES',face_count=len(faces))
                        else:
                            gallery[sid]={'student_id':sid,'student_name':name,'embedding':faces[0]['embedding']}
                            entry.update(status='ENROLLED',detection_confidence=faces[0]['detection_confidence'])
                    status.append(entry)
                self._finish_enrollment('READY',gallery,status,None)
                logging.info('Student verification ready: %d of %d roster records enrolled',len(gallery),len(status))
        except Exception as exc:
            logging.exception('Student enrollment failed')
            self._finish_enrollment('FAILED',{},[],f'{type(exc).__name__}: {exc}')

    def _finish_enrollment(self,state,gallery,status,error):
        with self.enroll_lock:
            self.gallery,self.roster_status,self.enrollment_state,self.enrollment_error=gallery,status,state,error

    @staticmethod
    def _roster_entry(row,photo):
        sid,name,path=row
        if photo is None: shown=None
        else:
            try: shown=str(photo.relative_to(DATA))
            except ValueError: shown=photo.name
        return {'student_id':sid,'student_name':name,'image_path':path,'reference_photo':shown}

    # Called by: controller GET /students/roster.
    def roster(self):
        with self.enroll_lock:
            info={'state':self.enrollment_state,'error':self.enrollment_error,'threshold':self.threshold,'margin':self.margin,
                  'enrolled':len(self.gallery),'students':[dict(s) for s in self.roster_status]}
        info.update(self.identity.describe() if self.identity and self.identity.available else {'model':'ArcFace','detector':'retinaface'})
        if not info['students']:
            info['students']=[dict(self._roster_entry(r,resolve_photo(r[2],r[1])),status=info['state']) for r in self.roster_rows]
        return info

    # ---- Detection + verification ---------------------------------------------
    # Called by: record_detection.
    def detect(self,frame,rid):
        with self.camera_lock:
            if self.model is None or self.recording!=rid:
                self.model=PersonService(YoloModel(WEIGHTS/'yolov8n.pt')); self.recording=rid
            persons=self.model.detect(frame)['persons']
            faces,message=self.verify_faces(frame,persons)
            counts=Counter(f['status'] for f in faces)
            overall=VERIFIED if counts[VERIFIED] else NOT_MATCHED if counts[NOT_MATCHED] else UNVERIFIED
            return {'persons':persons,'person_count':len(persons),'faces':faces,'face_count':len(faces),
                    'verified_count':counts[VERIFIED],'not_matched_count':counts[NOT_MATCHED],
                    'verification_status':overall,'verification_message':message}

    # Called by: detect.
    def verify_faces(self,frame,persons):
        state=self.start_enrollment() if self.enrollment_state=='NOT_STARTED' else self.enrollment_state
        if state!='READY':
            # Messages are shown to users, so they name no technology; details stay in the server log.
            reason={'LOADING':'Face verification is starting; faces stay unverified until it is ready.',
                    'MODEL_UNAVAILABLE':'Face verification is unavailable. Please contact the administrator.',
                    'FAILED':'Face verification is unavailable. Please contact the administrator.'}.get(state,state)
            return self._fallback_faces(frame,persons,state.lower()),reason
        try:
            with self.model_lock:
                detections=self.identity.faces(frame)
        except Exception as exc:
            logging.exception('Face verification failed on a camera frame')
            return self._fallback_faces(frame,persons,'verification_error'),'This frame could not be checked; the next one will be.'
        with self.enroll_lock: gallery=self.gallery
        faces=[]
        for face in detections:
            result={'bbox':face['bbox'],'detection_confidence':face['detection_confidence'],'detector':'retinaface',
                    'track_id':owner_track(face['bbox'],persons),'status':UNVERIFIED,'student_id':None,'student_name':None,
                    'distance':None,'threshold':self.threshold}
            if not gallery: result['reason']='no_enrolled_students'
            elif not face['comparable']: result['reason']='face_too_small'
            else:
                status,sid,distance=match_face(face['embedding'],gallery,self.threshold,self.margin)
                result.update(status=status,distance=round(distance,4))
                if sid: result.update(student_id=sid,student_name=gallery[sid]['student_name'])
            faces.append(result)
        message=None if gallery else 'No student is enrolled yet; check the enrolled students list.'
        return faces,message

    def _fallback_faces(self,frame,persons,reason):
        """Face boxes only (OpenCV Haar) while the verification models are not ready."""
        try:
            if self.face_detector is None: self.face_detector=FaceDetector()
            boxes=self.face_detector.predict(frame)
        except RuntimeError:
            boxes=[]
        return [{'bbox':f['bbox'],'detection_confidence':None,'detector':'opencv-haar','track_id':owner_track(f['bbox'],persons),
                 'status':UNVERIFIED,'student_id':None,'student_name':None,'distance':None,'threshold':None,'reason':reason} for f in boxes]

    # Called by: record_detection. Publishes VerificationCompleted (Event-Driven).
    def confirm_and_store(self,rid,owner,faces,frame_no):
        """Store a result once it repeats on two consecutive processed frames.

        A verified student is keyed by student ID (not by the YOLO track, whose anonymous ID can
        change between 1-per-second snapshots); a Not Matched face by its track. Each student,
        and each unknown track, is stored once per camera session.
        """
        stored=[]
        for face in faces:
            if face['status'] not in (VERIFIED,NOT_MATCHED): continue
            if face['status']==VERIFIED: key=(rid,'student',face['student_id'])
            else: key=(rid,'track',face['track_id']) if face['track_id'] is not None else (rid,'unknown')
            state=self.tracks.setdefault(key,{'last':None,'streak':0,'saved':False})
            if state['last']!=frame_no:  # several faces with the same key in one frame count once
                state['streak']=state['streak']+1 if state['last']==frame_no-1 else 1
                state['last']=frame_no
            face['confirmed']=state['streak']>=CONFIRM_FRAMES
            if face['confirmed'] and not state['saved']:
                record={k:face[k] for k in ('track_id','status','student_id','student_name','distance','threshold','detection_confidence','bbox')}
                record['model']='ArcFace+RetinaFace'
                record['id']=self.repository.verification(rid,owner,record)
                state['saved']=True; stored.append(record)
                if self.bus: self.bus.publish(VERIFICATION_COMPLETED,dict(record,recording_id=rid,actor=owner))
        return stored

    # ---- Camera session / recording ------------------------------------------
    # Called by: controller POST /students/recordings.
    def start_recording(self,rid,owner,mime):
        with self.camera_lock:
            s=self.session
            if s and s['rid']!=rid and monotonic()-s['seen']<SESSION_TIMEOUT:
                raise ValueError('Another camera session is already active. Stop it first, or wait a few seconds if it was closed.')
            self.repository.start_recording(rid,owner,mime)
            self.session={'rid':rid,'owner':owner,'seen':monotonic()}
    def _touch(self,rid):
        with self.camera_lock:
            if self.session and self.session['rid']==rid: self.session['seen']=monotonic()
    # Called by: controller POST /students/recordings/{id}/chunks.
    def save_chunk(self,rid,owner,seq,raw):
        result=self.repository.chunk(rid,owner,seq,raw); self._touch(rid); return result
    # Called by: controller POST /students/recordings/{id}/stop.
    def stop_recording(self,rid,owner):
        self.repository.stop(rid,owner)
        with self.camera_lock:
            if self.session and self.session['rid']==rid: self.session=None
            self.tracks={k:v for k,v in self.tracks.items() if k[0]!=rid}
            self.frames.pop(rid,None)
    # Called by: controller POST /students/camera (one frame per second from the browser).
    def record_detection(self,frame,rid,owner):
        self.repository.check(rid,owner)
        result=self.detect(frame,rid)
        with self.camera_lock:
            frame_no=self.frames[rid]=self.frames.get(rid,0)+1
            try: stored=self.confirm_and_store(rid,owner,result['faces'],frame_no)
            except Exception as exc:  # keep the live camera working; report the storage problem instead
                logging.exception('Saving a verification result failed')
                stored=[]; result['storage_error']=f'{type(exc).__name__}: {exc}'
            result['stored_verifications']=len(stored)
        self.repository.detection(rid,owner,result)
        self._touch(rid)
        return result
    def history(self): return self.repository.history()
    def verifications(self): return self.repository.verifications()

    def recordings(self): return self.repository.recordings()
    def get_recording(self,rid): return self.repository.recording(rid)
    def footage(self,rid): return self.repository.footage(rid)
