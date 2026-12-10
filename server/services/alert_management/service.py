# Alert Management service — Service layer (rules for alerts).
# Event-Driven: create_alert subscribes to IncidentDetected (connected in server/main.py); no service calls it directly.
from threading import RLock
from uuid import uuid4
from datetime import datetime, timezone

class AlertService:
    def __init__(self, repository=None):
        self.repository = repository
        self.alerts = repository.all() if repository else []
        self.lock = RLock()
    # Called by: the event bus when IncidentDetected is published.
    def create_alert(self, event):
        with self.lock:
            self.alerts.append({**event, 'alert_id':str(uuid4()), 'status':'PENDING_REVIEW', 'created_at':datetime.now(timezone.utc).isoformat()})
            if self.repository: self.repository.save(self.alerts)
    def all(self):
        with self.lock: return [a.copy() for a in self.alerts]
    # Called by: VideoService.process (to return the alerts of an upload).
    def for_video(self, video_id):
        return [a for a in self.all() if a['video_id']==video_id]
    # Called by: controller PATCH /alerts/{id} (administrator).
    def review(self, alert_id, status, username):
        with self.lock:
            for a in self.alerts:
                if a['alert_id']==alert_id:
                    if a['status']!='PENDING_REVIEW': raise ValueError('Already reviewed')
                    a.update(status=status, reviewed_by=username, reviewed_at=datetime.now(timezone.utc).isoformat())
                    if self.repository: self.repository.save(self.alerts)
                    return a.copy()
            raise KeyError(alert_id)
