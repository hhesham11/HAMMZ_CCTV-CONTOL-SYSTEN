# Called by: StudentService.enroll (reference photos) and StudentService.verify_faces (camera frames).
"""Model layer: RetinaFace face detection + ArcFace face embeddings (through DeepFace).

This adapter only wraps the AI models. Matching rules (threshold, ambiguity margin,
which students are enrolled) live in the Student Verification business service.

Nothing here fabricates a prediction. If DeepFace / TensorFlow cannot be imported,
``available`` is False and ``error`` explains why, so the service can report the real
model status instead of pretending to verify anyone.

DeepFace looks for weights in ``$DEEPFACE_HOME/.deepface/weights`` (``DEEPFACE_HOME``
defaults to the user's home folder), so the existing ``~/.deepface/weights/retinaface.h5``
and ``~/.deepface/weights/arcface_weights.h5`` are reused without downloading again.
"""
import os
import numpy as np

MODEL_NAME = 'ArcFace'
DETECTOR_BACKEND = 'retinaface'
DISTANCE_METRIC = 'cosine'
# DeepFace's published cosine-distance threshold for ArcFace. Used only if the
# installed DeepFace version does not expose its own threshold table.
FALLBACK_THRESHOLD = 0.68


def cosine_distance(a, b):
    a = np.asarray(a, dtype=np.float64).ravel()
    b = np.asarray(b, dtype=np.float64).ravel()
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if norm == 0:
        return 1.0
    return float(1.0 - np.dot(a, b) / norm)


def default_threshold():
    """Cosine-distance threshold: env override, else DeepFace's own value for ArcFace."""
    configured = os.getenv('CAMPUS_ARCFACE_THRESHOLD')
    if configured:
        return float(configured)
    try:
        from deepface.modules.verification import find_threshold
        return float(find_threshold(MODEL_NAME, DISTANCE_METRIC))
    except Exception:
        return FALLBACK_THRESHOLD


class IdentityModel:
    """Finds faces with RetinaFace and returns one ArcFace embedding per face."""

    def __init__(self, min_face_confidence=0.9, min_face_size=40):
        self.min_face_confidence = min_face_confidence
        self.min_face_size = min_face_size
        self.error = None
        try:
            from deepface import DeepFace
            self._deepface = DeepFace
        except Exception as exc:  # ImportError, or TensorFlow failing to load
            self._deepface = None
            self.error = f'{type(exc).__name__}: {exc}'

    @property
    def available(self):
        return self._deepface is not None

    def describe(self):
        return {'model': MODEL_NAME, 'detector': DETECTOR_BACKEND, 'metric': DISTANCE_METRIC}

    def faces(self, image_bgr):
        """Return faces found in a BGR image as dicts with bbox, confidence and embedding.

        ``enforce_detection=False`` makes DeepFace return the whole image with
        confidence 0 when it finds no face; the confidence filter drops that entry.
        """
        if not self.available:
            raise RuntimeError(self.error or 'DeepFace is not available')
        rows = self._deepface.represent(img_path=image_bgr, model_name=MODEL_NAME,
                                        detector_backend=DETECTOR_BACKEND,
                                        enforce_detection=False, align=True)
        height, width = image_bgr.shape[:2]
        found = []
        for row in rows or []:
            confidence = row.get('face_confidence', row.get('confidence')) or 0.0
            if float(confidence) < self.min_face_confidence:
                continue
            area = row.get('facial_area') or {}
            x, y = max(0, int(area.get('x', 0))), max(0, int(area.get('y', 0)))
            w, h = int(area.get('w', 0)), int(area.get('h', 0))
            if w <= 0 or h <= 0 or (x == 0 and y == 0 and w >= width and h >= height):
                continue
            found.append({'bbox': [x, y, min(width, x + w), min(height, y + h)],
                          'detection_confidence': round(float(confidence), 4),
                          'comparable': min(w, h) >= self.min_face_size,
                          'embedding': np.asarray(row['embedding'], dtype=np.float32)})
        return found
