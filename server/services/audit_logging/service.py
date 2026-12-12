# Audit Logging service — Service layer.
# record is called by: the audit middleware in server/main.py (every change request), the login route,
# and the event bus as a subscriber of IncidentDetected and VerificationCompleted (Event-Driven).
class AuditService:
    def __init__(self,repository): self.repository=repository
    def record(self,actor,action,status): self.repository.append(actor,action,status)
    def history(self): return self.repository.all()
