# Alert Management service — Repository layer: the `alerts` MySQL table. Called by: AlertService only.
import json
from server.database import connection
class AlertRepository:
    def __init__(self,path=None):
        with connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS alerts (alert_id CHAR(36) PRIMARY KEY, payload JSON NOT NULL, created TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6))')
    def all(self):
        with connection() as c:
            c.execute('SELECT payload FROM alerts ORDER BY created'); return [json.loads(r['payload']) for r in c.fetchall()]
    # Inserts or updates only the alerts passed in (AlertService passes just the ones that changed).
    def save(self,alerts):
        with connection() as c:
            if alerts: c.executemany('INSERT INTO alerts(alert_id,payload) VALUES (%s,%s) ON DUPLICATE KEY UPDATE payload=VALUES(payload)',[(a['alert_id'],json.dumps(a)) for a in alerts])
