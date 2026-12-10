# Data access for the Repository layer: every repository opens its MySQL connection here.
# One `with connection()` block = one transaction (commit on success, rollback on error).
"""Shared connection factory; repositories own SQL and transactions."""
import os
from contextlib import contextmanager
@contextmanager
def connection():
    import mysql.connector
    db=mysql.connector.connect(host=os.getenv('CAMPUS_DB_HOST','127.0.0.1'),port=int(os.getenv('CAMPUS_DB_PORT','3306')),user=os.getenv('CAMPUS_DB_USER','campus'),password=os.environ['CAMPUS_DB_PASSWORD'],database=os.getenv('CAMPUS_DB_NAME','campus_ai'))
    c=db.cursor(dictionary=True)
    try:
        c.execute("SET time_zone = '+00:00'")
        yield c
        db.commit()
    except Exception:
        db.rollback(); raise
    finally:
        c.close(); db.close()
