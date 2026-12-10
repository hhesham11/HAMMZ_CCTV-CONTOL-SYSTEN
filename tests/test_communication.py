from server.events.event_bus import EventBus
from server.events.event_types import INCIDENT_DETECTED
from server.services.incident_detection.service import IncidentService
from server.services.alert_management.service import AlertService
from server.services.person_detection.service import PersonService

class FakeModel:
    def predict(self, frames): return {'label':'possible_fight','confidence':0.95}

def test_publish_subscribe():
    bus=EventBus(); alerts=AlertService()
    bus.subscribe(INCIDENT_DETECTED,alerts.create_alert)
    try:
        service=IncidentService(FakeModel(),bus)
        for i in range(3): service.detect([], 'demo', i, 2)
        bus.drain()
        assert len(alerts.for_video('demo'))==1
    finally: bus.close()

def test_person_interface():
    class FakePerson:
        def predict(self, frame): return [{'bbox':[1,2,3,4]}]
    assert PersonService(FakePerson()).detect(None)['person_count']==1
