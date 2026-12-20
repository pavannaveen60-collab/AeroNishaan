from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable, Optional


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(timestamp: datetime) -> str:
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class ReportCategory(str, Enum):
    FOG = "fog"
    MIST = "mist"
    SMOG = "smog"
    HAZE = "haze"
    SMOKE = "smoke"
    OPEN_WASTE_BURNING = "open_waste_burning"
    INDUSTRIAL_EMISSIONS = "industrial_emissions"
    DUST = "dust"
    VEHICLE_SMOKE = "vehicle_smoke"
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


class PrivacyStatus(str, Enum):
    PENDING = "pending"
    SANITIZED = "sanitized"
    REVIEW = "review"
    FAILED = "failed"


class ExportStatus(str, Enum):
    QUEUE = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class BoundingBox:
    left: float
    top: float
    width: float
    height: float
    confidence: Optional[float] = None
    uncertain: bool = False

    def to_dict(self) -> dict:
        return {
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
            "confidence": self.confidence,
            "uncertain": self.uncertain,
        }


@dataclass(frozen=True)
class Page:
    page: int
    page_size: int
    total: int

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "page_size": self.page_size,
            "total": self.total,
        }


@dataclass(frozen=True)
class PublicLocation:
    latitude: float
    longitude: float
    approximate: bool = True

    def to_dict(self) -> dict:
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "approximate": self.approximate,
        }


def approximate_public_location(latitude: float, longitude: float) -> PublicLocation:
    """Round coordinates to a coarse public grid, avoiding exact disclosure."""
    if not (-90 <= latitude <= 90):
        raise ValueError("latitude must be between -90 and 90")
    if not (-180 <= longitude <= 180):
        raise ValueError("longitude must be between -180 and 180")
    return PublicLocation(round(latitude, 2), round(longitude, 2), True)


def _enum_value(value: Any) -> Any:
    return value.value if isinstance(value, Enum) else value


@dataclass
class Report:
    id: str
    owner_id: str
    status: ReportStatus = ReportStatus.UPLOADED
    category: Optional[ReportCategory] = None
    public_location: Optional[PublicLocation] = None
    image_key: Optional[str] = None
    observed_at: datetime = field(default_factory=utc_now)
    submitted_at: datetime = field(default_factory=utc_now)
    exact_sha256: Optional[str] = None
    perceptual_hash: Optional[str] = None
    private_storage_ref: Optional[str] = None
    sanitized_storage_ref: Optional[str] = None
    related_report_ids: list[str] = field(default_factory=list)
    incident_id: Optional[str] = None
    privacy_status: PrivacyStatus = PrivacyStatus.PENDING
    limitations: list[str] = field(default_factory=list)
    seeded: bool = False
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def is_seeded(self) -> bool:
        return self.seeded

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "status": _enum_value(self.status),
            "category": _enum_value(self.category),
            "public_location": self.public_location.to_dict() if self.public_location else None,
            "image_key": self.image_key,
            "observed_at": utc_iso(self.observed_at),
            "submitted_at": utc_iso(self.submitted_at),
            "exact_sha256": self.exact_sha256,
            "perceptual_hash": self.perceptual_hash,
            "private_storage_ref": self.private_storage_ref,
            "sanitized_storage_ref": self.sanitized_storage_ref,
            "related_report_ids": list(self.related_report_ids),
            "incident_id": self.incident_id,
            "privacy_status": _enum_value(self.privacy_status),
            "limitations": list(self.limitations),
            "seeded": self.seeded,
            "is_seeded": self.seeded,
            "created_at": utc_iso(self.created_at),
            "updated_at": utc_iso(self.updated_at),
        }


@dataclass
class Incident:
    id: str
    owner_id: str
    report_id: str
    status: str = "review"
    public_location: Optional[PublicLocation] = None
    bbox: Optional[BoundingBox] = None
    description: Optional[str] = None
    seeded: bool = False
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def is_seeded(self) -> bool:
        return self.seeded

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "report_id": self.report_id,
            "status": self.status,
            "public_location": self.public_location.to_dict() if self.public_location else None,
            "description": self.description,
            "seeded": self.seeded,
            "is_seeded": self.seeded,
            "created_at": utc_iso(self.created_at),
            "updated_at": utc_iso(self.updated_at),
        }


class RepositoryError(Exception):
    pass


class NotFoundError(RepositoryError):
    pass


class ForbiddenError(RepositoryError):
    pass


@dataclass
class UploadSessionRecord:
    id: str
    owner_id: str
    status: str = "awaiting_content"
    content_type: str = "application/octet-stream"
    private_original_key: Optional[str] = None
    sanitized_key: Optional[str] = None
    created_at: datetime = field(default_factory=utc_now)
    expires_at: Optional[datetime] = None
    updated_at: datetime = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "status": self.status,
            "content_type": self.content_type,
            "private_original_key": self.private_original_key,
            "sanitized_key": self.sanitized_key,
            "created_at": utc_iso(self.created_at),
            "expires_at": utc_iso(self.expires_at) if self.expires_at else None,
            "updated_at": utc_iso(self.updated_at),
        }


@dataclass
class PDFExportJob:
    id: str
    owner_id: str
    incident_id: str
    status: ExportStatus = ExportStatus.QUEUE
    storage_ref: Optional[str] = None
    download_url: Optional[str] = None
    error_code: Optional[str] = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "incident_id": self.incident_id,
            "status": _enum_value(self.status),
            "storage_ref": self.storage_ref,
            "download_url": self.download_url,
            "error_code": self.error_code,
            "created_at": utc_iso(self.created_at),
            "updated_at": utc_iso(self.updated_at),
        }


class UploadSessionRepository(ABC):
    @abstractmethod
    def create(self, session: UploadSessionRecord) -> UploadSessionRecord:
        pass

    @abstractmethod
    def get(self, session_id: str, owner_id: str) -> UploadSessionRecord:
        pass

    @abstractmethod
    def update(self, session: UploadSessionRecord, owner_id: str) -> UploadSessionRecord:
        pass

    @abstractmethod
    def delete(self, session_id: str, owner_id: str) -> None:
        pass


class ReportRepository(ABC):
    @abstractmethod
    def create(self, report: Report) -> Report:
        """Create a report."""

    @abstractmethod
    def get(self, report_id: str, owner_id: str) -> Report:
        """Get a report only when owned by owner_id."""

    @abstractmethod
    def list_for_owner(self, owner_id: str) -> list[Report]:
        """List reports owned by owner_id."""

    @abstractmethod
    def update(self, report: Report, owner_id: str) -> Report:
        """Update a report only when owned by owner_id."""

    @abstractmethod
    def delete(self, report_id: str, owner_id: str) -> None:
        """Delete a report only when owned by owner_id."""

    @abstractmethod
    def seed(self, report: Report) -> Report:
        """Create explicitly seeded report data for local/demo use."""

    def create_report(self, report: Report) -> Report:
        return self.create(report)

    def get_report(self, report_id: str, owner_id: str) -> Report:
        return self.get(report_id, owner_id)

    def list_reports(self, owner_id: str) -> list[Report]:
        return self.list_for_owner(owner_id)

    def update_report(self, report: Report, owner_id: str) -> Report:
        return self.update(report, owner_id)

    def delete_report(self, report_id: str, owner_id: str) -> None:
        self.delete(report_id, owner_id)


class IncidentRepository(ABC):
    @abstractmethod
    def create(self, incident: Incident) -> Incident:
        """Create an incident."""

    @abstractmethod
    def get(self, incident_id: str, owner_id: str) -> Incident:
        """Get an incident only when owned by owner_id."""

    @abstractmethod
    def list_for_owner(self, owner_id: str) -> list[Incident]:
        """List incidents owned by owner_id."""

    @abstractmethod
    def update(self, incident: Incident, owner_id: str) -> Incident:
        """Update an incident only when owned by owner_id."""

    @abstractmethod
    def delete(self, incident_id: str, owner_id: str) -> None:
        """Delete an incident only when owned by owner_id."""

    @abstractmethod
    def seed(self, incident: Incident) -> Incident:
        """Create explicitly seeded incident data for local/demo use."""

    def create_incident(self, incident: Incident) -> Incident:
        return self.create(incident)

    def get_incident(self, incident_id: str, owner_id: str) -> Incident:
        return self.get(incident_id, owner_id)

    def list_incidents(self, owner_id: str) -> list[Incident]:
        return self.list_for_owner(owner_id)

    def update_incident(self, incident: Incident, owner_id: str) -> Incident:
        return self.update(incident, owner_id)

    def delete_incident(self, incident_id: str, owner_id: str) -> None:
        self.delete(incident_id, owner_id)

    def list_filtered(
        self,
        owner_id: str,
        status: Optional[str] = None,
        category: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        bbox: Optional[BoundingBox] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Incident], Page]:
        """Optional server-side filter contract for map-style incident queries."""
        incidents = self.list_for_owner(owner_id)
        if status:
            incidents = [item for item in incidents if item.status == status]
        if start_time:
            incidents = [item for item in incidents if item.created_at >= start_time]
        if end_time:
            incidents = [item for item in incidents if item.created_at <= end_time]
        total = len(incidents)
        offset = (max(1, page) - 1) * max(1, page_size)
        return (
            incidents[offset:offset + max(1, page_size)],
            Page(page=page, page_size=page_size, total=total),
        )


class PDFExportRepository(ABC):
    @abstractmethod
    def create(self, job: PDFExportJob) -> PDFExportJob:
        pass

    @abstractmethod
    def get(self, job_id: str, owner_id: str) -> PDFExportJob:
        pass

    @abstractmethod
    def update(self, job: PDFExportJob, owner_id: str) -> PDFExportJob:
        pass

    @abstractmethod
    def list_for_owner(self, owner_id: str) -> list[PDFExportJob]:
        pass
