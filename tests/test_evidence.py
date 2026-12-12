"""FR-03: a short evidence clip with the camera name is saved for every alert.

Real OpenCV on a synthetic video and the real VideoService pipeline; the fight model is an explicit fake,
so this checks the evidence flow, not detection accuracy.
"""
import cv2
import numpy as np
from server.config import EVIDENCE_BEFORE_SECONDS, EVIDENCE_AFTER_SECONDS
from server.events.event_bus import EventBus
from server.events.event_types import INCIDENT_DETECTED
from server.services.alert_management.service import AlertService
from server.services.incident_detection.service import IncidentService
from server.services.person_detection.service import PersonService
from server.services.video_processing.evidence import EvidenceClipper
from server.services.video_processing.service import VideoService
from server.services.video_processing.video_reader import VideoReader
from tests.adapters.results import ResultRepository


def video(path, seconds=12, fps=10):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (64, 48))
    for i in range(seconds * fps):
        writer.write(np.full((48, 64, 3), (i * 3) % 255, np.uint8))
    writer.release()
    return path


def frames_in(data, tmp_path):
    path = tmp_path / 'out.mp4'
    path.write_bytes(data)
    cap, n = cv2.VideoCapture(str(path)), 0
    while cap.read()[0]:
        n += 1
    cap.release()
    return n


def test_clip_contains_only_the_requested_window(tmp_path):
    data = EvidenceClipper().cut(video(tmp_path / 'v.mp4'), 2.0, 5.0)
    assert data and abs(frames_in(data, tmp_path) - 31) <= 1          # 2.0 s .. 5.0 s at 10 fps


def test_no_clip_when_nothing_can_be_read(tmp_path):
    assert EvidenceClipper().cut(tmp_path / 'missing.mp4', 0, 5) is None
    assert EvidenceClipper().cut(video(tmp_path / 'v.mp4', seconds=2), 30, 40) is None   # window after the end


class People:
    def predict(self, frame): return [{'bbox': [1, 1, 20, 40], 'track_id': 1, 'confidence': 0.9}]


class Fight:
    def predict(self, frames): return {'label': 'possible_fight', 'confidence': 0.95}


def analyse(tmp_path, clipper):
    bus, alerts, videos = EventBus(), AlertService(), ResultRepository(tmp_path / 'v')
    bus.subscribe(INCIDENT_DETECTED, alerts.create_alert)
    try:
        service = VideoService(VideoReader(), PersonService(People(), ResultRepository(tmp_path / 'p')),
                               IncidentService(Fight(), bus, ResultRepository(tmp_path / 'i')), alerts, bus, videos, clipper)
        return service.process(video(tmp_path / 'clip.mp4'), 'vid-1', camera='Main gate'), videos
    finally:
        bus.close()


def test_every_alert_gets_camera_and_evidence_clip(tmp_path):
    result, videos = analyse(tmp_path, EvidenceClipper())
    assert result['camera'] == 'Main gate' and len(result['alerts']) == 1
    alert = result['alerts'][0]
    assert alert['camera'] == 'Main gate' and alert['evidence_clip'] is True
    meta = videos.clip(alert['alert_id'])
    t = alert['timestamp_seconds']
    assert meta['camera'] == 'Main gate' and meta['start_s'] == max(0.0, t - EVIDENCE_BEFORE_SECONDS) and meta['end_s'] == t + EVIDENCE_AFTER_SECONDS
    assert frames_in(b''.join(videos.clip_footage(alert['alert_id'])), tmp_path) > 0


def test_clip_failure_never_stops_the_analysis(tmp_path):
    class Broken:
        def cut(self, *args): raise OSError('disk full')
    result, videos = analyse(tmp_path, Broken())
    alert = result['alerts'][0]
    assert alert['status'] == 'PENDING_REVIEW' and not alert.get('evidence_clip')   # alert kept, just no clip
    assert videos.clip(alert['alert_id']) is None
