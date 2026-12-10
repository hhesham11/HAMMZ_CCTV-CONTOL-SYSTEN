# Audit Logging service — Repository layer: the `audit_logs` MySQL table (rows are only added, never changed).
from server.database import connection
class AuditRepository:
    def __init__(self):
        with connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS audit_logs (id BIGINT AUTO_INCREMENT PRIMARY KEY, created TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6), actor VARCHAR(128), action VARCHAR(255), status VARCHAR(32))')
    def append(self,actor,action,status):
        with connection() as c: c.execute('INSERT INTO audit_logs(actor,action,status) VALUES (%s,%s,%s)',(actor,action,status))
    def all(self):
        with connection() as c:
            c.execute('SELECT id,created,actor,action,status FROM audit_logs ORDER BY id DESC LIMIT 500')
            return [dict(r,created=r['created'].isoformat()+'Z') for r in c.fetchall()]
