# Video Processing service — first filter of the Pipe-and-Filter pipeline: yields (time, frame) pairs.
# Called by: VideoService.process.
import cv2

class VideoReader:
    def read(self, path):
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                raise ValueError('Cannot open video')
            fps = cap.get(cv2.CAP_PROP_FPS) or 25
            index = 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                yield index / fps, frame
                index += 1
        finally:
            cap.release()
