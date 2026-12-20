from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
)


def serialize_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


UtcTimestamp = Annotated[
    AwareDatetime,
    PlainSerializer(serialize_utc, return_type=str, when_used="json"),
]


class SnakeCaseModel(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
        use_enum_values=False,
    )


class ReportCategory(str, Enum):
    FOG = "fog"
    SMOG = "smog"
    SMOKE = "smoke"
    DUST = "dust"
    UNCLEAR = "unclear"
    IRRELEVANT = "irrelevant"


class ReportStatus(str, Enum):
    UPLOADED = "uploaded"
    QUEUE = "queued"
    PROCESSING = "processing"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    RETAKE = "retake"
    REVIEW = "review"
    FAILED = "failed"


class AIConfidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class BoundingBox(SnakeCaseModel):
    left: float = Field(ge=0)
    top: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


class ApproximateLocation(SnakeCaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    approximate: Literal[True] = True


class Pagination(SnakeCaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    total: int = Field(default=0, ge=0)


class UploadCreateRequest(SnakeCaseModel):
    content_type: str = "application/octet-stream"


class UploadCreateResponse(SnakeCaseModel):
    id: str
    owner_id: str
    key: str
    content_type: str
    status: Literal["awaiting_content"] = "awaiting_content"


class UploadCompleteResponse(SnakeCaseModel):
    id: str
    owner_id: str
    key: str
    content_type: str
    size: int = Field(ge=0)
    stored_at: UtcTimestamp
    status: Literal["uploaded", "retake", "sanitized", "review"]
    image: dict[str, Any] = Field(default_factory=dict)
    privacy: dict[str, Any] = Field(default_factory=dict)
    integrity: dict[str, Any] = Field(default_factory=dict)
    raw_exposed: Literal[False] = False


class VisionResult(SnakeCaseModel):
    category: ReportCategory | None = None
    confidence: AIConfidence | None = None
    confidence_score: float | None = Field(default=None, ge=0, le=1)
    labels: list[str] = Field(default_factory=list)
    simulated: bool = True
    sources: list[str] = Field(default_factory=list)
    timestamp: UtcTimestamp | None = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value: Any) -> AIConfidence | None:
        if value is None:
            return None
        if isinstance(value, AIConfidence):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"low", "medium", "high"}:
                return AIConfidence(normalized)
        if isinstance(value, (int, float)):
            if value < 0.34:
                return AIConfidence.LOW
            if value < 0.67:
                return AIConfidence.MEDIUM
            return AIConfidence.HIGH
        raise ValueError("confidence must be low, medium, high, or numeric")


class ReportCreateRequest(SnakeCaseModel):
    upload_id: str = Field(min_length=1)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    seeded: bool = False


class ReportResult(SnakeCaseModel):
    category: ReportCategory | None = None
    status: Literal["available", "unavailable", "review"] = "unavailable"
    confidence: AIConfidence | None = None
    vision: VisionResult | None = None
    scientific_verification: Literal["not_requested", "not_available", "review"] = "not_available"
    sources: list[str] = Field(default_factory=list)
    timestamp: UtcTimestamp | None = None


class Report(SnakeCaseModel):
    id: str
    owner_id: str
    status: ReportStatus
    category: ReportCategory | None = None
    public_location: ApproximateLocation | None = None
    image_key: str | None = None
    result: ReportResult | None = None
    seeded: bool = False
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class ReportCreateAccepted(SnakeCaseModel):
    id: str
    status: Literal["queued"]
    report: Report


class Incident(SnakeCaseModel):
    id: str
    owner_id: str
    report_id: str
    status: Literal["review", "accepted", "rejected", "closed"] = "review"
    public_location: ApproximateLocation | None = None
    bbox: BoundingBox | None = None
    description: str | None = None
    seeded: bool = False
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class IncidentPage(SnakeCaseModel):
    items: list[Incident]
    pagination: Pagination


class ExportStatus(str, Enum):
    QUEUE = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Export(SnakeCaseModel):
    id: str
    owner_id: str
    status: ExportStatus
    download_url: str | None = None
    seeded: bool = False
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class ErrorDetail(SnakeCaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: UtcTimestamp
    request_id: str | None = None


class ErrorEnvelope(SnakeCaseModel):
    error: ErrorDetail
