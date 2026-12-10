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
