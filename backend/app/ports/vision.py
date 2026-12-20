from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Iterable, Mapping, Optional

from .repositories import ReportCategory, utc_iso, utc_now


class ImageQuality(str, Enum):
    GOOD = "good"
    BLURRY = "blurry"
    DARK = "dark"
    RETAKE = "retake"
    UNAVAILABLE = "unavailable"


class VisionRelevance(str, Enum):
    RELEVANT = "relevant"
    IRRELEVANT = "irrelevant"
    UNCLEAR = "unclear"


class VisionPrivacyConcern(str, Enum):
    FACE = "face"
    VEHICLE_PLATE = "vehicle_plate"
    LOCATION = "location"
    OTHER = "other"


class VisionConfidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class ExternalBoundingBox:
    kind: str
    left: float
    top: float
    width: float
    height: float
    confidence: float

    @classmethod
    def from_mapping(cls, value: Mapping) -> "ExternalBoundingBox":
        kind = str(value.get("kind", "unknown")).strip().lower()
        return cls(
            kind=kind,
            left=float(value["left"]),
            top=float(value["top"]),
            width=float(value["width"]),
            height=float(value["height"]),
            confidence=float(value.get("confidence", 0.0)),
        )

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class VisionAnalysis:
    category: Optional[ReportCategory]
    confidence: Optional[VisionConfidence | float]
    labels: tuple[str, ...] = ()
    simulated: bool = False
    sources: tuple[str, ...] = ()
    timestamp: datetime = field(default_factory=utc_now)
    relevance: Optional[VisionRelevance] = None
    image_quality: Optional[ImageQuality] = None
    visible_indicators: tuple[str, ...] = ()
    classification_reason: Optional[str] = None
    human_title: Optional[str] = None
    privacy_concerns: tuple[str, ...] = ()
    required_environmental_data: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        confidence = (
            self.confidence.value
            if isinstance(self.confidence, VisionConfidence)
            else self.confidence
        )
        return {
            "category": self.category.value if self.category else None,
            "confidence": confidence,
            "labels": list(self.labels),
            "simulated": self.simulated,
            "sources": list(self.sources),
            "timestamp": utc_iso(self.timestamp),
            "relevance": self.relevance.value if self.relevance else None,
            "image_quality": self.image_quality.value if self.image_quality else None,
            "visible_indicators": list(self.visible_indicators),
            "classification_reason": self.classification_reason,
            "human_title": self.human_title,
            "privacy_concerns": list(self.privacy_concerns),
            "required_environmental_data": list(self.required_environmental_data),
            "limitations": list(self.limitations),
        }


class VisionPort(ABC):
    @abstractmethod
    def analyze(
        self,
        image: bytes,
        content_type: str,
        metadata: Optional[dict] = None,
    ) -> VisionAnalysis:
        """Classify image content without leaking private image details."""

    def analyze_with_boxes(
        self,
        image: bytes,
        content_type: str,
        external_boxes: Optional[Iterable[ExternalBoundingBox]] = None,
        metadata: Optional[dict] = None,
    ) -> VisionAnalysis:
        """Optional external Rekognition/vision bounding-box integration hook."""
        return self.analyze(image, content_type, metadata)
