"""Alert Management rules: FR-05 (optional review comment) and FR-06 (escalate alerts not reviewed in time).

Uses the real AlertService and, in the last test, the real EventBus. No database or model is needed.
"""
from datetime import datetime, timedelta, timezone
from server.events.event_bus import EventBus
from server.events.event_types import ALERT_ESCALATED
from server.services.alert_management.service import AlertService


class RecordingBus:
    def __init__(self): self.events = []
    def publish(self, name, data): self.events.append((name, dict(data)))


def raise_alert(service, video='v-1'):
    service.create_alert({'video_id': video, 'timestamp_seconds': 2.0, 'label': 'possible_fight', 'confidence': 0.95, 'person_count': 2})
    return service.all()[-1]


def later(alert, seconds):
    return datetime.fromisoformat(alert['created_at']) + timedelta(seconds=seconds)


def test_review_keeps_an_optional_comment():
    service = AlertService()
    a, b = raise_alert(service), raise_alert(service, 'v-2')
    assert service.review(a['alert_id'], 'CONFIRMED', 'admin', '  Two students pushing  ')['comment'] == 'Two students pushing'
    assert 'comment' not in service.review(b['alert_id'], 'DISMISSED', 'admin', '   ')


def test_unreviewed_alert_escalates_once_after_the_deadline():
    bus = RecordingBus()
    service = AlertService(bus=bus, escalate_after=60)
    alert = raise_alert(service)
    assert service.escalate_overdue(later(alert, 59)) == []
    assert [a['alert_id'] for a in service.escalate_overdue(later(alert, 60))] == [alert['alert_id']]
    assert service.escalate_overdue(later(alert, 300)) == []          # never twice
    assert [name for name, _ in bus.events] == [ALERT_ESCALATED]
    assert service.all()[0]['escalated_at'] and service.all()[0]['status'] == 'PENDING_REVIEW'  # still waiting for a person (B1)


def test_reviewed_alert_is_never_escalated():
    bus = RecordingBus()
    service = AlertService(bus=bus, escalate_after=60)
    alert = raise_alert(service)
    service.review(alert['alert_id'], 'DISMISSED', 'admin')
    assert service.escalate_overdue(later(alert, 600)) == [] and bus.events == []


def test_escalated_alert_can_still_be_reviewed():
    service = AlertService(escalate_after=60)
    alert = raise_alert(service)
    service.escalate_overdue(later(alert, 61))
    assert service.review(alert['alert_id'], 'CONFIRMED', 'admin')['status'] == 'CONFIRMED'


def test_escalation_reaches_subscribers_through_the_event_bus():
    """Integration across components: AlertService → EventBus → subscriber (Audit Logging in main.py)."""
    bus, received = EventBus(), []
    bus.subscribe(ALERT_ESCALATED, received.append)
    try:
        service = AlertService(bus=bus, escalate_after=60)
        alert = raise_alert(service)
        service.escalate_overdue(datetime.now(timezone.utc) + timedelta(seconds=61))
        bus.drain()
        assert [e['alert_id'] for e in received] == [alert['alert_id']]
    finally:
        bus.close()


class SpyRepository:
    """Records which alerts each save call writes; stores them by id like the MySQL repository."""
    def __init__(self): self.rows, self.calls = {}, []
    def all(self): return [dict(a) for a in self.rows.values()]
    def save(self, alerts):
        self.calls.append([a['alert_id'] for a in alerts])
        self.rows.update({a['alert_id']: dict(a) for a in alerts})


def test_each_change_saves_only_the_alert_that_changed():
    # QAS-1 efficiency: saving is no longer proportional to the number of alerts already stored.
    repository = SpyRepository()
    service = AlertService(repository, escalate_after=60)
    a, b = raise_alert(service), raise_alert(service, 'v-2')
    service.review(a['alert_id'], 'CONFIRMED', 'admin')
    service.attach_evidence(b['alert_id'], {'evidence_clip': True})
    service.escalate_overdue(later(b, 60))
    assert repository.calls == [[a['alert_id']], [b['alert_id']], [a['alert_id']], [b['alert_id']], [b['alert_id']]]
    reloaded = {x['alert_id']: x for x in AlertService(repository).all()}  # e.g. after a restart
    assert reloaded[a['alert_id']]['status'] == 'CONFIRMED'
    assert reloaded[b['alert_id']]['evidence_clip'] and reloaded[b['alert_id']]['escalated_at']
