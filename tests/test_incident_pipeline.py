"""Incident detection pipeline on a real (synthetic) video file through the real VideoReader.

The X3D model is either missing (genuine MODEL_NOT_READY path) or an explicit fake, so these
tests check the Pipe-and-Filter flow, the event bus and alert creation, NOT model accuracy.
"""
import importlib.util, json, random
import cv2
import numpy as np
from server.events.event_bus import EventBus
from server.events.event_types import INCIDENT_DETECTED
from server.services.alert_management.service import AlertService
from server.services.incident_detection.model import X3DModel, model_status
from server.services.incident_detection.service import IncidentService
from server.services.person_detection.service import PersonService
from server.services.video_processing.service import VideoService
from server.services.video_processing.video_reader import VideoReader
from tests.adapters.results import ResultRepository
from training.clips import read_clip, clip_indices
from training.metrics import classification_metrics

def video(path, frames=40, fps=10):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (64, 48))
    for i in range(frames): writer.write(np.full((48, 64, 3), (i * 6) % 255, np.uint8))
    writer.release(); return path

class People:
    def predict(self, frame): return [{'bbox': [1, 1, 20, 40], 'track_id': 1, 'confidence': 0.9}]

def run(tmp_path, x3d):
    bus, alerts = EventBus(), AlertService()
    bus.subscribe(INCIDENT_DETECTED, alerts.create_alert)
    try:
        service = VideoService(VideoReader(), PersonService(People(), ResultRepository(tmp_path / 'p')),
                               IncidentService(x3d, bus, ResultRepository(tmp_path / 'i')), alerts, bus, ResultRepository(tmp_path / 'v'))
        return service.process(video(tmp_path / 'clip.mp4'), 'vid-1')
    finally: bus.close()

def test_missing_weights_never_fabricate_predictions(tmp_path):
    result = run(tmp_path, X3DModel(tmp_path / 'absent.pt'))
    labels = {s['activity']['label'] for s in result['samples']}
    assert result['frames_processed'] == 40 and labels <= {'COLLECTING_FRAMES', 'MODEL_NOT_READY'}
    assert 'MODEL_NOT_READY' in labels and result['alerts'] == []
    assert all(s['activity']['confidence'] is None for s in result['samples'])

def test_possible_fight_publishes_event_and_creates_one_alert(tmp_path):
    class Fight:
        def predict(self, frames):
            assert len(frames) == 4
            return {'label': 'possible_fight', 'confidence': 0.93}
    result = run(tmp_path, Fight())
    assert len(result['alerts']) == 1
    alert = result['alerts'][0]
    assert alert['status'] == 'PENDING_REVIEW' and alert['video_id'] == 'vid-1' and alert['confidence'] == 0.93
    json.dumps(result)

def pipeline(tmp_path, x3d):
    bus, alerts = EventBus(), AlertService()
    bus.subscribe(INCIDENT_DETECTED, alerts.create_alert)
    service = VideoService(VideoReader(), PersonService(People(), ResultRepository(tmp_path / 'p')),
                           IncidentService(x3d, bus, ResultRepository(tmp_path / 'i')), alerts, bus, ResultRepository(tmp_path / 'v'))
    return service, bus

class Scripted:
    """Returns the given labels in order (one per prediction); confidence 0.93 for possible_fight."""
    def __init__(self, labels): self.labels, self.calls = list(labels), 0
    def predict(self, frames):
        label = self.labels[self.calls] if self.calls < len(self.labels) else 'normal'
        self.calls += 1
        return {'label': label, 'confidence': 0.93 if label == 'possible_fight' else 0.9}

def predictions_per_video(tmp_path):
    counter = Scripted([])
    service, bus = pipeline(tmp_path / 'count', counter)
    try: service.process(video(tmp_path / 'count.mp4'), 'count')
    finally: bus.close()
    return counter.calls

def test_each_uploaded_video_gets_its_own_alert(tmp_path):
    # The first video ends while the fight is still going on; the next upload must still raise its own alert.
    n = predictions_per_video(tmp_path)
    service, bus = pipeline(tmp_path, Scripted(['possible_fight'] * (2 * n)))
    try:
        first = service.process(video(tmp_path / 'a.mp4'), 'vid-1')
        second = service.process(video(tmp_path / 'b.mp4'), 'vid-2')
    finally: bus.close()
    assert len(first['alerts']) == 1 and len(second['alerts']) == 1

def test_consecutive_count_does_not_carry_over_between_videos(tmp_path):
    # One violent prediction at the end of video 1 and one at the start of video 2 are not "2 in a row".
    n = predictions_per_video(tmp_path)
    labels = ['normal'] * (n - 1) + ['possible_fight'] + ['possible_fight'] + ['normal'] * (n - 1)
    service, bus = pipeline(tmp_path, Scripted(labels))
    try:
        first = service.process(video(tmp_path / 'a.mp4'), 'vid-1')
        second = service.process(video(tmp_path / 'b.mp4'), 'vid-2')
    finally: bus.close()
    assert first['alerts'] == [] and second['alerts'] == []

def test_training_clip_spacing_matches_inference(tmp_path):
    path = video(tmp_path / 'c.mp4', frames=40, fps=10)
    assert clip_indices(40, 10) == [13, 17, 21, 25]                   # 0.4 s spacing (4 frames at 10 fps), centred
    for seed in range(20):                                             # random training clips stay inside the video
        idx = clip_indices(40, 10, random.Random(seed))
        assert idx[0] >= 0 and idx[-1] <= 39 and [b - a for a, b in zip(idx, idx[1:])] == [4, 4, 4]
    frames = read_clip(path)
    assert len(frames) == 4 and frames[0].shape == (48, 64, 3)

def test_metrics_from_confusion_matrix():
    m = classification_metrics([0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1, 1, 1, 0])
    assert m['confusion_matrix'] == [[2, 1], [1, 3]]
    assert abs(m['accuracy'] - 5 / 7) < 1e-9
    assert abs(m['precision_violent'] - 0.75) < 1e-9 and abs(m['recall_violent'] - 0.75) < 1e-9
    assert abs(m['per_class']['normal']['f1'] - 2 / 3) < 1e-9

def test_model_status_reports_reality(tmp_path):
    weights = tmp_path / 'x3d_fight.pt'
    assert model_status(weights)['state'] == 'MODEL_NOT_READY'
    weights.write_bytes(b'placeholder'); weights.with_suffix('.json').write_text(json.dumps({'epochs': 1}))
    status = model_status(weights)
    expected = 'READY' if importlib.util.find_spec('torch') else 'RUNTIME_MISSING'
    assert status['state'] == expected and status['metadata'] == {'epochs': 1}


def test_people_are_searched_only_in_the_sampled_frames(tmp_path):
    # QAS-1 tactic "manage sampling rate": 40 frames at 10 fps = 4 s of video, one sample every 0.4 s = 10 samples.
    class Counting(People):
        def __init__(self): self.calls = 0
        def predict(self, frame):
            self.calls += 1
            return super().predict(frame)
    people, bus, alerts = Counting(), EventBus(), AlertService()
    try:
        service = VideoService(VideoReader(), PersonService(people, ResultRepository(tmp_path / 'p')),
                               IncidentService(X3DModel(tmp_path / 'absent.pt'), bus, ResultRepository(tmp_path / 'i')),
                               alerts, bus, ResultRepository(tmp_path / 'v'))
        result = service.process(video(tmp_path / 'clip.mp4'), 'vid-1')
    finally: bus.close()
    assert result['frames_processed'] == 40
    assert people.calls == len(result['samples']) == 10
    assert all(s['person_count'] == 1 for s in result['samples'])
