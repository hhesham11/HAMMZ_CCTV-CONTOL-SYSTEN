# Video Processing service — Service layer.
# Pipe-and-Filter: process passes every video through a chain of filters:
#   VideoReader.read (frames) → keep one frame every 0.4 s → PersonService.detect (people)
#   → IncidentService.detect (behavior) → results saved → EvidenceClipper.cut (FR-03: short clip per alert).
# Performance tactic "manage sampling rate" (QAS-1): people are searched only in the sampled frames, the same
# frames the fight model uses, instead of in every frame. The QAS-1 run of 2026-12-10 showed that searching every
# frame made analysis about 6x slower than the video itself. Trade-off: person tracks are less smooth.
# Alerts arrive through the event bus (Event-Driven).
from collections import deque
import logging
from server.config import EVIDENCE_BEFORE_SECONDS, EVIDENCE_AFTER_SECONDS

class VideoService:
    def __init__(self, reader, person, incident, alerts, bus, repository, clipper=None):
        self.reader = reader
        self.person = person
        self.incident = incident
        self.alerts = alerts
        self.bus = bus
        self.repository = repository
        self.clipper = clipper

    # Called by: analyze_upload (and tests). The Pipe-and-Filter chain is in this loop.
    def process(self, path, video_id, camera=None):
        frames = deque(maxlen=4)
        samples = []
        next_sample = 0.0
        count = 0
        for timestamp, frame in self.reader.read(path):
            count += 1
            if timestamp + 1e-6 < next_sample:
                continue  # not a sampled frame: no person search, no fight check
            next_sample = timestamp + 0.4
            persons = self.person.detect(frame)
            frames.append(frame.copy())
            activity = {'label': 'COLLECTING_FRAMES', 'confidence': None}
            if len(frames) == 4:
                activity = self.incident.detect(list(frames), video_id, round(timestamp, 3), persons['person_count'], camera=camera)
            samples.append({'timestamp_seconds': round(timestamp, 3), **persons, 'activity': activity})
        if not count:
            raise ValueError('Video contains no readable frames')
        self.bus.drain()
        self.save_evidence(path, video_id, camera)
        result = {'video_id': video_id, 'camera': camera, 'frames_processed': count,
                  'samples': samples, 'alerts': self.alerts.for_video(video_id)}
        self.person.save_results(video_id, samples)
        self.incident.save_results(video_id, samples)
        self.repository.save(video_id, result)
        return result

    # FR-03. Called by: process, once the alerts of this video exist. A clip that cannot be made never
    # stops the analysis (graceful degradation): the alert simply has no clip and the error is logged.
    def save_evidence(self, path, video_id, camera):
        if not self.clipper:
            return
        for alert in self.alerts.for_video(video_id):
            if alert.get('evidence_clip'):
                continue
            start = max(0.0, alert['timestamp_seconds'] - EVIDENCE_BEFORE_SECONDS)
            end = alert['timestamp_seconds'] + EVIDENCE_AFTER_SECONDS
            try:
                data = self.clipper.cut(path, start, end)
                if data:
                    self.repository.save_clip(alert['alert_id'], video_id, camera, start, end, data)
                    self.alerts.attach_evidence(alert['alert_id'], {'evidence_clip': True, 'clip_start_s': round(start, 2), 'clip_end_s': round(end, 2)})
            except Exception:
                logging.exception('Saving the evidence clip failed for alert %s', alert['alert_id'])

    # Called by: controller POST /analyze.
    def analyze_upload(self,path,video_id,filename,camera=None):
        self.repository.archive(video_id,path,filename)
        result=self.process(path,video_id,camera)
        result['filename']=filename
        self.repository.save(video_id,result)
        self.repository.archive_result(video_id,result)
        return result

    def get_result(self,video_id): return self.repository.find(video_id)
    def get_recording(self,video_id): return self.repository.recording(video_id)
    def footage(self,video_id): return self.repository.footage(video_id)
    def get_clip(self,alert_id): return self.repository.clip(alert_id)
    def clip_footage(self,alert_id): return self.repository.clip_footage(alert_id)
