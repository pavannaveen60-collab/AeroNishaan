from dataclasses import dataclass
from io import BytesIO
from typing import Iterable, Mapping

from PIL import Image


@dataclass(frozen=True)
class BoundingBox:
    kind: str
    left: float
    top: float
    width: float
    height: float
    confidence: float = 1.0
    uncertain: bool = False

    @classmethod
    def from_mapping(cls, value: Mapping) -> "BoundingBox":
        kind = str(value.get("kind", "unknown")).strip().lower()
        if kind not in {"face", "plate", "vehicle_plate"}:
            kind = "unknown"
        confidence = float(value.get("confidence", 1.0))
        uncertain = bool(
            value.get("uncertain", confidence < 0.75 or kind == "unknown")
        )
        return cls(
            kind="plate" if kind == "vehicle_plate" else kind,
            left=float(value["left"]),
            top=float(value["top"]),
            width=float(value["width"]),
            height=float(value["height"]),
            confidence=confidence,
            uncertain=uncertain,
        )

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
            "confidence": self.confidence,
            "uncertain": self.uncertain,
        }


@dataclass(frozen=True)
class PrivacyResult:
    sanitized_bytes: bytes
    content_type: str
    width: int
    height: int
    masked_boxes: tuple[BoundingBox, ...]
    uncertain_detections: tuple[BoundingBox, ...]
    status: str

    @property
    def needs_review(self) -> bool:
        return self.status == "review"

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "masked_count": len(self.masked_boxes),
            "uncertain_count": len(self.uncertain_detections),
            "status": self.status,
            "needs_review": self.needs_review,
            "masked_boxes": [box.to_dict() for box in self.masked_boxes],
            "uncertain_detections": [box.to_dict() for box in self.uncertain_detections],
        }


class PrivacyService:
    def __init__(
        self,
        face_scale_factor: float = 1.1,
        face_neighbors: int = 5,
        face_confidence_threshold: float = 0.75,
        blur_strength: int = 41,
    ):
        self.face_scale_factor = face_scale_factor
        self.face_neighbors = face_neighbors
        self.face_confidence_threshold = face_confidence_threshold
        self.blur_strength = blur_strength if blur_strength % 2 == 1 else blur_strength + 1

    def sanitize(
        self,
        image_bytes: bytes,
        external_boxes: Iterable[Mapping] | None = None,
    ) -> PrivacyResult:
        import cv2
        import numpy as np

        with Image.open(BytesIO(image_bytes)) as source:
            source.load()
            rgb = np.asarray(source.convert("RGB"))
            width, height = source.size
            format_name = source.format

        boxes = [BoundingBox.from_mapping(item) for item in (external_boxes or [])]
        boxes.extend(self._detect_faces(rgb))

        masked_boxes: list[BoundingBox] = []
        uncertain: list[BoundingBox] = []
        sanitized = rgb.copy()

        for box in boxes:
            left, top, right, bottom = self._pixel_bounds(box, width, height)
            if right <= left or bottom <= top:
                continue

            region = sanitized[top:bottom, left:right]
            if region.size:
                if box.uncertain:
                    cv2.rectangle(
                        sanitized,
                        (left, top),
                        (right - 1, bottom - 1),
                        (0, 0, 0),
                        thickness=-1,
                    )
                    uncertain.append(box)
                else:
                    sanitized[top:bottom, left:right] = cv2.GaussianBlur(
                        region,
                        (self.blur_strength, self.blur_strength),
                        0,
                    )

            masked_boxes.append(box)

        bgr = cv2.cvtColor(sanitized, cv2.COLOR_RGB2BGR)
        success, encoded = cv2.imencode(
            ".jpg",
            bgr,
            [int(cv2.IMWRITE_JPEG_QUALITY), 90],
        )
        if not success:
            raise ValueError("could not encode sanitized image")

        status = "review" if uncertain else "sanitized"
        return PrivacyResult(
            sanitized_bytes=encoded.tobytes(),
            content_type="image/jpeg",
            width=width,
            height=height,
            masked_boxes=tuple(self._deduplicate(masked_boxes)),
            uncertain_detections=tuple(self._deduplicate(uncertain)),
            status=status,
        )

    def _detect_faces(self, rgb) -> list[BoundingBox]:
        try:
            import cv2

            cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            )
            if cascade.empty():
                return []
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            detections = cascade.detectMultiScale(
                gray,
                scaleFactor=self.face_scale_factor,
                minNeighbors=self.face_neighbors,
                minSize=(24, 24),
            )
            return [
                BoundingBox(
                    kind="face",
                    left=float(left),
                    top=float(top),
                    width=float(face_width),
                    height=float(face_height),
                    confidence=1.0,
                    uncertain=False,
                )
                for left, top, face_width, face_height in detections
            ]
        except Exception:
            return []

    @staticmethod
    def _pixel_bounds(
        box: BoundingBox,
        image_width: int,
        image_height: int,
    ) -> tuple[int, int, int, int]:
        if box.width <= 1 and box.height <= 1:
            left = int(box.left * image_width)
            top = int(box.top * image_height)
            right = int((box.left + box.width) * image_width)
            bottom = int((box.top + box.height) * image_height)
        else:
            left = int(box.left)
            top = int(box.top)
            right = int(box.left + box.width)
            bottom = int(box.top + box.height)
        return (
            max(0, left),
            max(0, top),
            min(image_width, max(0, right)),
            min(image_height, max(0, bottom)),
        )

    @staticmethod
    def _deduplicate(boxes: Iterable[BoundingBox]) -> list[BoundingBox]:
        unique: list[BoundingBox] = []
        for box in boxes:
            if not any(
                existing.kind == box.kind
                and abs(existing.left - box.left) < 2
                and abs(existing.top - box.top) < 2
                for existing in unique
            ):
                unique.append(box)
        return unique
