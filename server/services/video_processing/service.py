# Video Processing service — Service layer.
# Pipe-and-Filter: process passes every video through a chain of filters:
#   VideoReader.read (frames) → PersonService.detect (people) → keep one frame every 0.4 s
#   → IncidentService.detect (behavior) → results saved. Alerts arrive through the event bus (Event-Driven).
from collections import deque

class VideoService:
    def __init__(self, reader, person, incident, alerts, bus, repository):
        self.reader = reader
        self.person = person
        self.incident = incident
        self.alerts = alerts
        self.bus = bus
        self.repository = repository

    # Called by: analyze_upload (and tests). The Pipe-and-Filter chain is in this loop.
    def process(self, path, video_id):
        frames = deque(maxlen=4)
        samples = []
        next_sample = 0.0
        count = 0
        for timestamp, frame in self.reader.read(path):
            persons = self.person.detect(frame)
            count += 1
            if timestamp + 1e-6 < next_sample:
                continue
            next_sample = timestamp + 0.4
            frames.append(frame.copy())
            activity = {'label': 'COLLECTING_FRAMES', 'confidence': None}
            if len(frames) == 4:
                activity = self.incident.detect(list(frames), video_id, round(timestamp, 3), persons['person_count'])
            samples.append({'timestamp_seconds': round(timestamp, 3), **persons, 'activity': activity})
        if not count:
            raise ValueError('Video contains no readable frames')
        self.bus.drain()
        result = {'video_id': video_id, 'frames_processed': count,
                  'samples': samples, 'alerts': self.alerts.for_video(video_id)}
        self.person.save_results(video_id, samples)
        self.incident.save_results(video_id, samples)
        self.repository.save(video_id, result)
        return result

    # Called by: controller POST /analyze.
    def analyze_upload(self,path,video_id,filename):
        self.repository.archive(video_id,path,filename)
        result=self.process(path,video_id)
        result['filename']=filename
        self.repository.save(video_id,result)
        self.repository.archive_result(video_id,result)
        return result

    def get_result(self,video_id): return self.repository.find(video_id)
    def get_recording(self,video_id): return self.repository.recording(video_id)
    def footage(self,video_id): return self.repository.footage(video_id)
