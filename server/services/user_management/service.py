# User Management service — Service layer: accounts, sessions and passwords.
# current is called by permissions.current_user on every request and by the audit middleware in server/main.py.
from threading import RLock
from time import time
from .security import hash_password, check_password, new_token

class UserService:
    def __init__(self, repository):
        self.repository = repository
        self.sessions = {}
        self.lock = RLock()
    @staticmethod
    def public(record):
        return {k: v for k,v in record.items() if k != 'password_hash'}
    def create(self, username, password, role):
        with self.lock:
            records = self.repository.all()
            if username in records: raise ValueError('Username already exists')
            records[username] = dict(username=username, password_hash=hash_password(password), role=role, active=True)
            self.repository.save_all(records)
            return self.public(records[username])
    def login(self, username, password):
        with self.lock:
            record = self.repository.all().get(username)
            if not record or not record['active'] or not check_password(record['password_hash'], password): return None
            token = new_token()
            self.sessions[token] = (username, time()+3600)
            return {'token':token, 'user':self.public(record)}
    def current(self, token):
        with self.lock:
            session = self.sessions.get(token)
            if not session or session[1] < time():
                self.sessions.pop(token, None)
                return None
            record = self.repository.all().get(session[0])
            return self.public(record) if record and record['active'] else None
    def logout(self, token):
        with self.lock: self.sessions.pop(token, None)
    def list_users(self):
        return [self.public(r) for r in self.repository.all().values()]
    def reset_password(self, username, password):
        """Administrator sets a new password; stored only as an Argon2 hash. Existing sessions end."""
        with self.lock:
            records = self.repository.all()
            if username not in records: raise KeyError(username)
            records[username]['password_hash'] = hash_password(password)
            self.repository.save_all(records)
            self.sessions = {t:s for t,s in self.sessions.items() if s[0]!=username}
            return self.public(records[username])
    def update(self, username, role, active):
        with self.lock:
            records = self.repository.all()
            if username not in records: raise KeyError(username)
            record = records[username]
            if record['role']=='administrator' and record['active'] and (role!='administrator' or not active):
                if sum(r['role']=='administrator' and r['active'] for r in records.values()) <= 1:
                    raise ValueError('Keep at least one active administrator')
            record.update(role=role, active=active)
            self.repository.save_all(records)
            self.sessions = {t:s for t,s in self.sessions.items() if s[0]!=username}
            return self.public(record)
