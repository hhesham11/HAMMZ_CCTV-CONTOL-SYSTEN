import json
from threading import RLock
class AlertRepository:
    def __init__(self, path):
        self.path = path
        self.lock = RLock()
    def all(self):
        with self.lock:
            return json.loads(self.path.read_text()) if self.path.exists() else []
    def save(self, alerts):
        with self.lock:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(alerts, indent=2))
            tmp.replace(self.path)
