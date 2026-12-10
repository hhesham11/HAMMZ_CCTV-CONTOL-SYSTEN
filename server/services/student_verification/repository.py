# Student Verification service — Repository layer: the one class the service talks to; the SQL is in mysql_repository.py.
from . import mysql_repository as db

class StudentRepository:
    def __init__(self, path=None): self.path=path
    initialize=staticmethod(db.initialize)
    start_recording=staticmethod(db.start_recording)
    chunk=staticmethod(db.chunk)
    detection=staticmethod(db.detection)
    verification=staticmethod(db.verification)
    verifications=staticmethod(db.verifications)
    stop=staticmethod(db.stop)
    history=staticmethod(db.history)
    def check(self,rid,owner):
        with db.connection() as cursor: db.check(cursor,rid,owner)

    recordings=staticmethod(db.recordings)
    recording=staticmethod(db.recording)
    footage=staticmethod(db.footage)
