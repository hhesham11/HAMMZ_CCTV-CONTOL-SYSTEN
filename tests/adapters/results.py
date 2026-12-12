import json
from uuid import uuid4

class ResultRepository:
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
    def save(self, video_id, result):
        target = self.folder / f'{video_id}.json'
        tmp = self.folder / f'{uuid4()}.tmp'
        tmp.write_text(json.dumps(result, indent=2))
        tmp.replace(target)
    def find(self, video_id):
        path = self.folder / f'{video_id}.json'
        return json.loads(path.read_text()) if path.exists() else None
    # FR-03 evidence clips: metadata in <alert>.clip.json, bytes in <alert>.mp4 (same interface as the MySQL repository)
    def save_clip(self, alert_id, video_id, camera, start_s, end_s, data):
        (self.folder / f'{alert_id}.mp4').write_bytes(data)
        (self.folder / f'{alert_id}.clip.json').write_text(json.dumps(dict(alert_id=alert_id, video_id=video_id, camera=camera, start_s=start_s, end_s=end_s)))
    def clip(self, alert_id):
        path = self.folder / f'{alert_id}.clip.json'
        return json.loads(path.read_text()) if path.exists() else None
    def clip_footage(self, alert_id):
        yield (self.folder / f'{alert_id}.mp4').read_bytes()
