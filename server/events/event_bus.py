# Event-Driven architecture: in-process publish/subscribe bus.
# Publishers: IncidentService.detect (IncidentDetected) and StudentService.confirm_and_store (VerificationCompleted).
# Subscribers (connected in server/main.py): AlertService.create_alert and AuditService.record.
from queue import Queue
from threading import Thread
import logging

class EventBus:
    """In-process asynchronous publish/subscribe, one consumer thread."""
    def __init__(self):
        self.handlers = {}
        self.queue = Queue(maxsize=100)
        self.worker = Thread(target=self._run, daemon=True)
        self.worker.start()

    def subscribe(self, name, handler):
        self.handlers.setdefault(name, []).append(handler)

    # Called by publishers. Returns at once; subscribers run on the bus thread.
    def publish(self, name, data):
        self.queue.put((name, dict(data)))

    def _run(self):
        while True:
            item = self.queue.get()
            try:
                if item is None:
                    return
                name, data = item
                for handler in self.handlers.get(name, []):
                    try:
                        handler(dict(data))
                    except Exception:
                        logging.exception('Event handler failed')
            finally:
                self.queue.task_done()

    # Called by: VideoService.process, so an upload's alerts exist before its result is returned.
    def drain(self):
        self.queue.join()

    def close(self):
        self.queue.put(None)
        self.worker.join()
