# Person Detection service — Model layer: wraps the person detector and tracker. predict is called by PersonService.detect.
class YoloModel:
    def __init__(self, weights='yolov8n.pt'):
        from ultralytics import YOLO
        self.model = YOLO(str(weights))

    def predict(self, frame):
        result = self.model.track(frame, classes=[0], tracker='bytetrack.yaml',
                                  persist=True, conf=0.5, verbose=False, device='cpu')[0]
        people = []
        for box in result.boxes:
            people.append({'bbox': [int(x) for x in box.xyxy[0].tolist()],
                           'confidence': float(box.conf.item()),
                           'track_id': int(box.id.item()) if box.id is not None else None})
        return people
