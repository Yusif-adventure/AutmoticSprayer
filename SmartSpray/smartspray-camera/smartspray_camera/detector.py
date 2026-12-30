"""Person detection. Everything that knows about YOLO lives in this file."""
from dataclasses import dataclass

PERSON_CLASS = 0  # "person" in the COCO dataset the model was trained on


@dataclass(frozen=True)
class Person:
    box: tuple[int, int, int, int]  # x1, y1, x2, y2 in pixels
    confidence: float


class YoloPersonDetector:
    def __init__(self, model_name: str = "yolo11n.pt", min_confidence: float = 0.35):
        # Imported here because it is slow, and the tests do not need it.
        from ultralytics import YOLO, settings

        settings.update({"sync": False})  # no usage analytics from a room camera
        self._model = YOLO(model_name)  # downloaded on first use (about 6 MB)
        self._min_confidence = min_confidence

    def detect(self, frame) -> list[Person]:
        result = self._model.predict(
            frame, classes=[PERSON_CLASS], conf=self._min_confidence, verbose=False
        )[0]
        return [
            Person(tuple(int(v) for v in box.xyxy[0].tolist()), float(box.conf[0]))
            for box in result.boxes
        ]
