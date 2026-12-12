# Person Detection service — Repository layer (shared results table, kind='persons').
from server.services.video_processing.repository import ResultRepository

class PersonRepository(ResultRepository):
    """Stores only person detection results."""
