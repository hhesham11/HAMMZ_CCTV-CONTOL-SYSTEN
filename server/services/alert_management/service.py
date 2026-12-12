# Alert Management service — Service layer (rules for alerts).
# Event-Driven: create_alert subscribes to IncidentDetected (connected in server/main.py); no service calls it directly.
# FR-06: escalate_overdue publishes AlertEscalated for alerts nobody answered in time; the Audit Logging
# service subscribes to it. The watchdog thread started in server/main.py calls it every few seconds.
from threading import RLock, Event, Thread
from uuid import uuid4
from datetime import datetime, timezone
import logging
from server.config import ESCALATE_AFTER_SECONDS
from server.events.event_types import ALERT_ESCALATED

class AlertService:
    def __init__(self, repository=None, bus=None, escalate_after=ESCALATE_AFTER_SECONDS):
        self.repository = repository
        self.bus = bus
        self.escalate_after = escalate_after
        self.alerts = repository.all() if repository else []
        self.lock = RLock()
        self._stop = Event()
    # Called by: the event bus when IncidentDetected is published.
    # Performance (QAS-1): only the alert that changed is saved, never the whole list again. Saving every alert on
    # each change got slower as alerts piled up, and it held the lock that GET /alerts (the dashboard) waits on.
    def create_alert(self, event):
        with self.lock:
            alert = {**event, 'alert_id':str(uuid4()), 'status':'PENDING_REVIEW', 'created_at':datetime.now(timezone.utc).isoformat()}
            self.alerts.append(alert)
            if self.repository: self.repository.save([alert])
    def all(self):
        with self.lock: return [a.copy() for a in self.alerts]
    # Called by: VideoService.process (to return the alerts of an upload).
    def for_video(self, video_id):
        return [a for a in self.all() if a['video_id']==video_id]
    # Called by: controller PATCH /alerts/{id} (administrator). FR-05: the comment is optional.
    def review(self, alert_id, status, username, comment=None):
        with self.lock:
            for a in self.alerts:
                if a['alert_id']==alert_id:
                    if a['status']!='PENDING_REVIEW': raise ValueError('Already reviewed')
                    a.update(status=status, reviewed_by=username, reviewed_at=datetime.now(timezone.utc).isoformat())
                    if comment and comment.strip(): a['comment'] = comment.strip()
                    if self.repository: self.repository.save([a])
                    return a.copy()
            raise KeyError(alert_id)

    # FR-03. Called by: VideoService.process after it saved the evidence clip of an alert.
    def attach_evidence(self, alert_id, info):
        with self.lock:
            for a in self.alerts:
                if a['alert_id'] == alert_id:
                    a.update(info)
                    if self.repository: self.repository.save([a])
                    return a.copy()
        raise KeyError(alert_id)

    # FR-06. Called by: the watchdog thread (start_watchdog) and tests.
    # An alert still pending `escalate_after` seconds after it was raised is escalated once.
    def escalate_overdue(self, now=None):
        now = now or datetime.now(timezone.utc)
        escalated = []
        with self.lock:
            for a in self.alerts:
                if a['status'] != 'PENDING_REVIEW' or a.get('escalated_at'):
                    continue
                if (now - datetime.fromisoformat(a['created_at'])).total_seconds() >= self.escalate_after:
                    a['escalated_at'] = now.isoformat()
                    escalated.append(a.copy())
            if escalated and self.repository: self.repository.save(escalated)
        for a in escalated:  # publish outside the lock; subscribers run on the bus thread
            if self.bus: self.bus.publish(ALERT_ESCALATED, {'alert_id': a['alert_id'], 'video_id': a.get('video_id'),
                                                         'created_at': a['created_at'], 'escalated_at': a['escalated_at']})
        return escalated

    # Called by: server/main.py lifespan (start and stop with the server).
    def start_watchdog(self, interval=5.0):
        def loop():
            while not self._stop.wait(interval):
                try: self.escalate_overdue()
                except Exception: logging.exception('Alert escalation check failed')
        Thread(target=loop, daemon=True, name='alert-escalation').start()
    def stop_watchdog(self):
        self._stop.set()
