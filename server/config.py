# Shared folder paths used by all services (datasets, weights, outputs, uploads).
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets'
WEIGHTS = ROOT / 'weights'
OUTPUT = ROOT / 'outputs'
UPLOADS = ROOT / 'uploads'
for folder in (OUTPUT, UPLOADS):
    folder.mkdir(exist_ok=True)
