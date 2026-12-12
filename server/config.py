# Shared folder paths used by all services (datasets, weights, outputs, uploads).
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets'
WEIGHTS = ROOT / 'weights'
OUTPUT = ROOT / 'outputs'
UPLOADS = ROOT / 'uploads'
for folder in (OUTPUT, UPLOADS):
    folder.mkdir(exist_ok=True)

# FR-06: an alert that nobody confirms or dismisses within this many seconds is escalated.
ESCALATE_AFTER_SECONDS = float(os.getenv('CAMPUS_ESCALATION_SECONDS', '60'))
# FR-03: the evidence clip covers this many seconds before and after the moment the alert was raised.
EVIDENCE_BEFORE_SECONDS = 6.0
EVIDENCE_AFTER_SECONDS = 2.0
