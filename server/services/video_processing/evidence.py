# Video Processing service — last filter of the Pipe-and-Filter pipeline: cuts the short evidence clip (FR-03).
# Called by: VideoService.process, once per alert, after the alerts of the video exist.
# Adapter layer (like video_reader.py): only OpenCV and a temporary file; no database, no business rules.
import os
import tempfile
import cv2


class EvidenceClipper:
    def cut(self, path, start_s, end_s):
        """MP4 bytes of the footage between start_s and end_s (seconds), or None if nothing could be read."""
        cap = cv2.VideoCapture(str(path))
        fd, out = tempfile.mkstemp(suffix='.mp4')
        os.close(fd)
        writer, frames = None, 0
        try:
            if not cap.isOpened():
                return None
            fps = cap.get(cv2.CAP_PROP_FPS) or 25
            index = 0
            while True:  # read in order (more reliable than seeking in compressed video)
                ok, frame = cap.read()
                if not ok or index / fps > end_s:
                    break
                if index / fps >= start_s:
                    if writer is None:
                        height, width = frame.shape[:2]
                        writer = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*'mp4v'), fps, (width, height))
                    writer.write(frame)
                    frames += 1
                index += 1
            if writer is not None:
                writer.release()
                writer = None
            if not frames:
                return None
            with open(out, 'rb') as file:
                return file.read()
        finally:
            if writer is not None:
                writer.release()
            cap.release()
            os.remove(out)
