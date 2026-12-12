# Incident Detection service — Model layer: wraps the trained video classifier (weights/x3d_fight.pt).
# X3DModel.predict is called by IncidentService.detect. preprocess is also used by training/train_incident.py,
# so training and the running system prepare frames in exactly the same way.
import json
import cv2
import numpy as np

def preprocess(frames):
    images = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2RGB), (160,160)) for f in frames]
    x = np.asarray(images, dtype=np.float32) / 255.0
    return ((x - 0.45) / 0.225).transpose(3,0,1,2).copy()

def model_status(path):
    """Actual X3D status: weights present?, PyTorch importable?, training metadata if recorded."""
    status = {'weights_file': path.name, 'weights_available': path.exists(), 'state': 'MODEL_NOT_READY',
              'error': None, 'metadata': None}
    meta = path.with_suffix('.json')
    if meta.exists():
        try: status['metadata'] = json.loads(meta.read_text())
        except (OSError, ValueError) as exc: status['error'] = f'Unreadable metadata: {exc}'
    if path.exists():
        try:
            import torch  # noqa: F401
            status['state'] = 'READY'
        except Exception as exc:
            status.update(state='RUNTIME_MISSING', error=f'{type(exc).__name__}: {exc}')
    return status

class X3DModel:
    def __init__(self, path):
        self.model = None
        self.error = None
        if path.exists():
            try:
                import torch
                self.torch = torch
                self.model = torch.jit.load(str(path), map_location='cpu').eval()
            except Exception as exc:  # weights present but PyTorch missing or file unreadable
                self.error = f'{type(exc).__name__}: {exc}'

    def predict(self, frames):
        if self.model is None:
            return {'label': 'MODEL_NOT_READY', 'confidence': None}
        with self.torch.inference_mode():
            x = self.torch.from_numpy(preprocess(frames)).unsqueeze(0)
            probabilities = self.model(x).softmax(dim=1)[0]
        i = int(probabilities.argmax())
        return {'label': ['normal','possible_fight'][i], 'confidence': float(probabilities[i])}
