import json
import secrets
from hashlib import sha256
from pathlib import Path
from datetime import datetime, timezone
from typing import Iterable, Optional

from ..ports.storage import (
    AuthorizedDownload,
    StoragePort,
    StoredObject,
    UploadSession,
    UploadSessionStatus,
    utc_now,
)


class ForbiddenObjectError(PermissionError):
    pass


class LocalStorageAdapter(StoragePort):
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, UploadSession] = {}
        self._download_tokens: dict[str, tuple[str, datetime, str]] = {}

    def _safe_owner_dir(self, owner_id: str) -> Path:
        if not owner_id or owner_id in {".", ".."} or "/" in owner_id or "\\" in owner_id:
            raise ValueError("owner_id must be a single safe path component")
        owner_dir = self.root / owner_id
        owner_dir.mkdir(parents=True, exist_ok=True)
        return owner_dir

    @staticmethod
    def _safe_component(value: str) -> str:
        if not value or value in {".", ".."}:
            raise ValueError("unsafe storage component")
        if "/" in value or "\\" in value or "\x00" in value:
            raise ForbiddenObjectError("path separators and traversal are forbidden")
        return value

    def _safe_path(self, owner_id: str, key: str) -> Path:
        if not key:
            raise ValueError("key is required")
        owner_dir = self._safe_owner_dir(owner_id).resolve()
        candidate = (owner_dir / key).resolve()
        if candidate != owner_dir and owner_dir not in candidate.parents:
            raise ForbiddenObjectError("object key escapes the owner's private storage")
        return candidate

    def _scoped_path(
        self,
        owner_id: str,
        scope: str,
        upload_id: str,
        filename: str = "image.bin",
    ) -> Path:
        owner = self._safe_component(owner_id)
        scope = self._safe_component(scope)
        upload_id = self._safe_component(upload_id)
        filename = self._safe_component(filename)
        if scope not in {"private_original", "sanitized"}:
            raise ForbiddenObjectError("unknown storage scope")
        owner_dir = self._safe_owner_dir(owner)
        candidate = (owner_dir / scope / upload_id / filename).resolve()
        scoped_root = (owner_dir / scope).resolve()
        if scoped_root not in candidate.parents:
            raise ForbiddenObjectError("object escapes its storage scope")
        return candidate

    def put(
        self,
        owner_id: str,
        key: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        path = self._safe_path(owner_id, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        stored_at = utc_now()
        metadata_path = self._metadata_path(owner_id, key)
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.write_text(
            json.dumps({"content_type": content_type, "stored_at": stored_at.isoformat()}),
            encoding="utf-8",
        )
        return StoredObject(owner_id, key, content_type, len(content), stored_at)

    def get(self, owner_id: str, key: str) -> bytes:
        path = self._safe_path(owner_id, key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path.read_bytes()

    def metadata(self, owner_id: str, key: str) -> StoredObject:
        path = self._safe_path(owner_id, key)
        if not path.is_file():
            raise FileNotFoundError(key)
        metadata_path = self._metadata_path(owner_id, key)
        content_type = "application/octet-stream"
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            content_type = metadata.get("content_type", content_type)
            if metadata.get("stored_at"):
                modified = datetime.fromisoformat(metadata["stored_at"].replace("Z", "+00:00"))
        return StoredObject(owner_id, key, content_type, path.stat().st_size, modified)

    def exists(self, owner_id: str, key: str) -> bool:
        return self._safe_path(owner_id, key).is_file()

    def delete(self, owner_id: str, key: str) -> None:
        path = self._safe_path(owner_id, key)
        if not path.is_file():
            raise FileNotFoundError(key)
        path.unlink()
        metadata_path = self._metadata_path(owner_id, key)
        if metadata_path.is_file():
            metadata_path.unlink()

    def list_for_owner(self, owner_id: str) -> Iterable[StoredObject]:
        owner_dir = self._safe_owner_dir(owner_id).resolve()
        for path in sorted(owner_dir.rglob("*")):
            if path.is_file() and ".metadata" not in path.relative_to(owner_dir).parts:
                key = path.relative_to(owner_dir).as_posix()
                yield self.metadata(owner_id, key)

    def _metadata_path(self, owner_id: str, key: str) -> Path:
        owner_dir = self._safe_owner_dir(owner_id)
        digest = sha256(key.encode("utf-8")).hexdigest()
        return owner_dir / ".metadata" / f"{digest}.json"

    def put_original(
        self,
        owner_id: str,
        upload_id: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        path = self._scoped_path(owner_id, "private_original", upload_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return StoredObject(
            owner_id,
            f"private_original/{upload_id}/image.bin",
            content_type,
            len(content),
            utc_now(),
        )

    def put_sanitized(
        self,
        owner_id: str,
        upload_id: str,
        content: bytes,
        content_type: str,
    ) -> StoredObject:
        path = self._scoped_path(owner_id, "sanitized", upload_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return StoredObject(
            owner_id,
            f"sanitized/{upload_id}/image.bin",
            content_type,
            len(content),
            utc_now(),
        )

    def get_original(self, owner_id: str, upload_id: str) -> bytes:
        path = self._scoped_path(owner_id, "private_original", upload_id)
        if not path.is_file():
            raise FileNotFoundError(upload_id)
        return path.read_bytes()

    def get_sanitized(self, owner_id: str, upload_id: str) -> bytes:
        path = self._scoped_path(owner_id, "sanitized", upload_id)
        if not path.is_file():
            raise FileNotFoundError(upload_id)
        return path.read_bytes()

    def safe_image_url(
        self,
        owner_id: str,
        upload_id: str,
        expires_seconds: int = 300,
    ) -> AuthorizedDownload:
        sanitized = self._scoped_path(owner_id, "sanitized", upload_id)
        if not sanitized.is_file():
            raise FileNotFoundError(upload_id)
        expires_seconds = max(1, min(expires_seconds, 900))
        expires_at = datetime.now(timezone.utc).astimezone(timezone.utc)
        expires_at = expires_at.fromtimestamp(
            expires_at.timestamp() + expires_seconds,
            tz=timezone.utc,
        )
        token = secrets.token_urlsafe(32)
        self._download_tokens[token] = (owner_id, expires_at, upload_id)
        url = f"/api/v1/uploads/{upload_id}/sanitized?download_token={token}"
        return AuthorizedDownload(
            url=url,
            expires_at=expires_at,
            object_kind="sanitized",
        )

    def create_upload_session(
        self,
        owner_id: str,
        upload_id: str,
        content_type: str,
        expires_seconds: int = 900,
    ) -> tuple[UploadSession, Optional[dict]]:
        owner_id = self._safe_component(owner_id)
        upload_id = self._safe_component(upload_id)
        created_at = datetime.now(timezone.utc)
        expires_at = created_at.fromtimestamp(
            created_at.timestamp() + max(1, min(expires_seconds, 3600)),
            tz=timezone.utc,
        )
        session = UploadSession(
            id=upload_id,
            owner_id=owner_id,
            status=UploadSessionStatus.AWAITING_CONTENT,
            content_type=content_type,
            created_at=created_at,
            expires_at=expires_at,
        )
        self._sessions[f"{owner_id}:{upload_id}"] = session
        return (
            session,
            {
                "method": "PUT",
                "url": f"/api/v1/uploads/{upload_id}/content",
                "expires_at": session.expires_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
            },
        )

    def delete_upload(
        self,
        owner_id: str,
        upload_id: str,
        include_original: bool = True,
    ) -> None:
        owner_id = self._safe_component(owner_id)
        upload_id = self._safe_component(upload_id)
        for scope in (("private_original", "sanitized") if include_original else ("sanitized",)):
            directory = self._safe_owner_dir(owner_id) / scope / upload_id
            directory = directory.resolve()
            owner_scope = (self._safe_owner_dir(owner_id) / scope).resolve()
            if directory == owner_scope or owner_scope not in directory.parents:
                raise ForbiddenObjectError("unsafe upload deletion scope")
            if directory.is_dir():
                for path in sorted(directory.rglob("*"), reverse=True):
                    if path.is_file():
                        path.unlink()
                if directory.exists():
                    directory.rmdir()
        self._sessions.pop(f"{owner_id}:{upload_id}", None)
