import json
import sqlite3
from threading import RLock
from contextlib import closing

class UserRepository:
    def __init__(self, path):
        self.path = path.with_suffix('.sqlite3')
        self.lock = RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS migration (name TEXT PRIMARY KEY)')
            if not db.execute("SELECT 1 FROM migration WHERE name='legacy_json'").fetchone():
                if path.exists():
                    for r in json.loads(path.read_text()).values():
                        db.execute('INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?)', (r['username'],r['password_hash'],r['role'],int(r['active'])))
                db.execute("INSERT INTO migration VALUES ('legacy_json')")
    def all(self):
        with self.lock, closing(sqlite3.connect(self.path)) as db:
            return {u:dict(username=u,password_hash=p,role=r,active=bool(a)) for u,p,r,a in db.execute('SELECT username,password_hash,role,active FROM users')}
    def save_all(self, records):
        with self.lock, closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM users')
            db.executemany('INSERT INTO users VALUES (?, ?, ?, ?)', [(r['username'],r['password_hash'],r['role'],int(r['active'])) for r in records.values()])
