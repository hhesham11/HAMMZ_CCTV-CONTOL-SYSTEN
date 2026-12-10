# Student Verification service — Model layer: plain face boxes, used only while face verification is still starting.
"""Anonymous face localization; no biometric identity matching."""
import cv2

class FaceDetector:
    def __init__(self):
        self.cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        if self.cascade.empty():
            raise RuntimeError('OpenCV face cascade unavailable')

    def predict(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes = self.cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
        return [{'bbox': [int(x), int(y), int(x+w), int(y+h)]} for x,y,w,h in boxes]
