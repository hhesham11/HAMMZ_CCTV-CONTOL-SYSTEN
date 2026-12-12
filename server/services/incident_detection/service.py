# Incident Detection service — Service layer.
# Pipe-and-Filter: detect is one filter inside VideoService.process (4 frames in → behavior label out).
# Event-Driven: detect publishes IncidentDetected; it never calls Alert Management directly.
from server.events.event_types import INCIDENT_DETECTED
from server.config import WEIGHTS
from .model import model_status

class IncidentService:
    def __init__(self, model=None, bus=None, repository=None):
        self.repository = repository
        self.model = model
        self.bus = bus
        # Alert state is kept per video: a fight at the end of one upload must neither suppress the next
        # upload's alert nor count towards its "2 in a row".
        self.state = {}

    # Called by: VideoService.process for every 4-frame window. camera: name given on upload (FR-03), kept in the event.
    def detect(self, frames, video_id, timestamp, person_count, camera=None):
        result = self.model.predict(frames)
        state = self.state.setdefault(video_id, {'streak': 0, 'active': False})
        positive = result['label'] == 'possible_fight' and result['confidence'] >= 0.8
        state['streak'] = state['streak'] + 1 if positive else 0
        if state['streak'] >= 2 and not state['active']:
            state['active'] = True
            self.bus.publish(INCIDENT_DETECTED, {'video_id': video_id, 'camera': camera,
                'timestamp_seconds': timestamp, 'person_count': person_count, **result})
        if not positive:
            state['active'] = False
        return result

    # Called by: VideoService.process when the video is finished.
    def save_results(self, video_id, samples):
        self.state.pop(video_id, None)  # the video is finished
        self.repository.save(video_id, [{"timestamp_seconds":s["timestamp_seconds"], **s["activity"]} for s in samples])

    def get_results(self, video_id): return self.repository.find(video_id)

    def history(self): return self.repository.history()

    # Called by: controller GET /incidents/model-status.
    def model_status(self): return model_status(WEIGHTS / 'x3d_fight.pt')
