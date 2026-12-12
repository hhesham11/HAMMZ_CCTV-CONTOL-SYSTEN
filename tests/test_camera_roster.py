from pathlib import Path
from unittest.mock import patch
from server.services.student_verification.service import StudentService

def test_actual_roster_format():
    data=Path('datasets/students/students.csv').read_bytes()
    with patch('server.services.student_verification.service.db.initialize') as initialize:
        assert StudentService(None).import_csv(data)=={'imported':4}
        rows=initialize.call_args.args[0]
        assert len(rows)==4 and len({r[0] for r in rows})==4
