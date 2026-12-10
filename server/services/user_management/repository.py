# User Management service — Repository layer: the `users` MySQL table.
from server.database import connection
class UserRepository:
    def __init__(self,path=None):
        with connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS users (username VARCHAR(128) PRIMARY KEY,password_hash TEXT NOT NULL,role VARCHAR(32) NOT NULL,active BOOLEAN NOT NULL)')
    def all(self):
        with connection() as c:
            c.execute('SELECT * FROM users')
            return {r['username']:dict(r,active=bool(r['active'])) for r in c.fetchall()}
    def save_all(self,records):
        with connection() as c:
            c.executemany('INSERT INTO users VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE password_hash=VALUES(password_hash),role=VALUES(role),active=VALUES(active)',[(r['username'],r['password_hash'],r['role'],r['active']) for r in records.values()])
