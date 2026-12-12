import numpy as np
from server.services.student_verification.model import FaceDetector

def test_blank_image_has_no_faces():
    assert FaceDetector().predict(np.zeros((120,120,3),dtype=np.uint8)) == []
