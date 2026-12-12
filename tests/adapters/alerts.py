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
        """Inserts or updates the given alerts by alert_id, like the MySQL repository."""
        with self.lock:
            stored = {a['alert_id']: a for a in self.all()}
            stored.update({a['alert_id']: a for a in alerts})
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(list(stored.values()), indent=2))
            tmp.replace(self.path)
