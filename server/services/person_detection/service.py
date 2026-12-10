# Person Detection service — Service layer.
# detect is called by: VideoService.process (a Pipe-and-Filter step) and StudentService.detect (live camera).
class PersonService:
    def __init__(self, model=None, repository=None):
        self.model = model
        self.repository = repository
    def detect(self, frame):
        persons = self.model.predict(frame)
        return {'persons': persons, 'person_count': len(persons)}
    # Called by: VideoService.process.
    def save_results(self, video_id, samples):
        self.repository.save(video_id, [{'timestamp_seconds':s['timestamp_seconds'], 'persons':s['persons'], 'person_count':s['person_count']} for s in samples])
    def get_results(self, video_id): return self.repository.find(video_id)
