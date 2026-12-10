# Incident Detection service — Repository layer (shared results table, kind='incidents').
from server.services.video_processing.repository import ResultRepository
class IncidentRepository(ResultRepository):
    """Incident-specific history in shared relational results table."""
