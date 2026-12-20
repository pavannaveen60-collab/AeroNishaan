from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Iterable, Literal, Optional


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(timestamp: datetime) -> str:
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class StoredObject:
    owner_id: str
    key: str
    content_type: str
    size: int
    stored_at: datetime

    def to_dict(self) -> dict:
        return {
            "owner_id": self.owner_id,
            "key": self.key,
            "content_type": self.content_type,
            "size": self.size,
            "stored_at": utc_iso(self.stored_at),
        }


class UploadSessionStatus(str, Enum):
    AWAITING_CONTENT = "awaiting_content"
    UPLOADED = "uploaded"
    RETAKE = "retake"
    FAILED = "failed"


@dataclass(frozen=True)
class UploadSession:
    id: str
    owner_id: str
    status: UploadSessionStatus
    content_type: str
    private_original_key: Optional[str] = None
    sanitized_key: Optional[str] = None
    created_at: datetime = field(default_factory=utc_now)
    expires_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "status": self.status.value,
            "content_type": self.content_type,
            "private_original_key": self.private_original_key,
            "sanitized_key": self.sanitized_key,
            "created_at": utc_iso(self.created_at),
            "expires_at": utc_iso(self.expires_at) if self.expires_at else None,
        }


@dataclass(frozen=True)
class AuthorizedDownload:
    url: str
    expires_at: datetime
    object_kind: Literal["sanitized"]


class StoragePort(ABC):
    """Private/sanitized object operations; public URLs may only reference sanitized objects."""

    @abstractmethod
    def put(
        self,
        owner_id: str,
        key: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        """Store private content owned by one user."""

    @abstractmethod
    def get(self, owner_id: str, key: str) -> bytes:
        """Read private content only for its owner."""

    @abstractmethod
    def metadata(self, owner_id: str, key: str) -> StoredObject:
        """Read object metadata only for its owner."""

    @abstractmethod
    def exists(self, owner_id: str, key: str) -> bool:
        """Check whether an owned object exists."""

    @abstractmethod
    def delete(self, owner_id: str, key: str) -> None:
        """Delete private content only for its owner."""

    @abstractmethod
    def list_for_owner(self, owner_id: str) -> Iterable[StoredObject]:
        """List private objects owned by the requested user."""

    @abstractmethod
    def put_original(
        self,
        owner_id: str,
        upload_id: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        """Store the private original outside public/sanitized namespaces."""

    @abstractmethod
    def put_sanitized(
        self,
        owner_id: str,
        upload_id: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        """Store the privacy-redacted copy that may be publicly addressed."""

    @abstractmethod
    def get_original(self, owner_id: str, upload_id: str) -> bytes:
        """Read only an owner's private original."""

    @abstractmethod
    def get_sanitized(self, owner_id: str, upload_id: str) -> bytes:
        """Read only the owner's sanitized copy."""

    @abstractmethod
    def safe_image_url(
        self,
        owner_id: str,
        upload_id: str,
        expires_seconds: int = 300,
    ) -> AuthorizedDownload:
        """Create a short-lived authorized URL only for a sanitized object.

        Implementations must reject missing uploads and never produce a URL for
        an original/private object key.
        """

    @abstractmethod
    def create_upload_session(
        self,
        owner_id: str,
        upload_id: str,
        content_type: str,
        expires_seconds: int = 900,
    ) -> tuple[UploadSession, Optional[dict]]:
        """Create a session and optional provider-specific direct-upload parameters."""

    @abstractmethod
    def delete_upload(
        self,
        owner_id: str,
        upload_id: str,
        include_original: bool = True,
    ) -> None:
        """Safely delete only the requested owner's upload objects."""
