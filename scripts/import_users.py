"""Optional one-time import from your own old Campus Sentinel SQLite/JSON account file.
Run with Campus AI stopped. Existing accounts in the new DB are never overwritten.
"""
import argparse, json, sqlite3
from pathlib import Path
from contextlib import closing
from server.services.user_management.repository import UserRepository

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);a=p.parse_args()
    if not a.source.is_file(): raise SystemExit('Source does not exist')
    if a.source.suffix=='.json': rows=list(json.loads(a.source.read_text()).values())
    else:
        with closing(sqlite3.connect(a.source)) as db:
            db.row_factory=sqlite3.Row; rows=[dict(r) for r in db.execute('SELECT username,password_hash,role,active FROM users')]
    repo=UserRepository(); current=repo.all(); added=0
    for r in rows:
        if r['username'] in current: continue
        if r['role'] not in ('administrator','operator','auditor') or not r['password_hash'].startswith('$argon2'): raise ValueError('Unexpected account format')
        current[r['username']]=dict(r,active=bool(r['active'])); added+=1
    if not any(r['active'] and r['role']=='administrator' for r in current.values()): raise ValueError('Imported accounts must include an active administrator')
    repo.save_all(current); print(f'Imported {added} account(s); existing accounts untouched.')
if __name__=='__main__': main()
