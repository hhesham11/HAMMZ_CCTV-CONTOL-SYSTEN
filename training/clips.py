"""Clip sampling shared by dataset validation, training and evaluation (no PyTorch import).

Inference (VideoService) keeps one frame every 0.4 s and classifies the last 4, so a
training clip is also 4 frames spaced ~0.4 s apart. Both paths use the same
``preprocess()`` from the incident detection model layer.
"""
import cv2

FRAMES = 4
SPACING_SECONDS = 0.4
VIDEO_SUFFIXES = {'.mp4', '.avi', '.mov'}


def _fps(cap):
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    return fps if 0 < fps <= 240 else 25


def clip_indices(total, fps, rng=None):
    """Frame indices for one clip: centred for evaluation, random start for training."""
    step = max(1, round(fps * SPACING_SECONDS))
    last_start = max(0, total - 1 - (FRAMES - 1) * step)
    start = rng.randint(0, last_start) if rng is not None else last_start // 2
    return [min(max(0, total - 1), start + j * step) for j in range(FRAMES)]


def _read(path, wanted):
    """Read the wanted frame indices sequentially (more reliable than seeking)."""
    cap = cv2.VideoCapture(str(path))
    got, index, needed = {}, 0, set(wanted)
    try:
        if not cap.isOpened():
            raise ValueError(f'Cannot open video: {path}')
        while index <= max(needed) and cap.grab():
            if index in needed:
                ok, frame = cap.retrieve()
                if ok:
                    got[index] = frame
            index += 1
    finally:
        cap.release()
    return got, index


def video_info(path):
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return None
        return {'fps': _fps(cap), 'frames': int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
    finally:
        cap.release()


def read_clip(path, rng=None):
    info = video_info(path)
    if info is None:
        raise ValueError(f'Cannot open video: {path}')
    total = info['frames'] if info['frames'] > 0 else 10**6
    wanted = clip_indices(total, info['fps'], rng)
    got, read = _read(path, wanted)
    if len(got) < len(set(wanted)):  # frame count metadata was wrong: retry with the real length
        wanted = clip_indices(read, info['fps'], rng)
        got, _ = _read(path, wanted)
    if read < 1 or len(got) < len(set(wanted)):
        raise ValueError(f'Unreadable clip: {path}')
    return [got[i] for i in wanted]
