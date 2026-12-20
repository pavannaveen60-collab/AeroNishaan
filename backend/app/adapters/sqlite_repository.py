import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..ports.repositories import (
    BoundingBox,
    ExportStatus,
    ForbiddenError,
    Incident,
    IncidentRepository,
    NotFoundError,
    PDFExportJob,
    PDFExportRepository,
    Page,
    PrivacyStatus,
    PublicLocation,
    Report,
    ReportCategory,
    ReportRepository,
    ReportStatus,
    UploadSessionRecord,
    UploadSessionRepository,
)


def _utc(value: Any) -> datetime:
    if isinstance(value, datetime):
        timestamp = value
    else:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _location_json(location: Optional[PublicLocation]) -> Optional[str]:
    return json.dumps(location.to_dict()) if location else None


def _location(value: Optional[str]) -> Optional[PublicLocation]:
    if not value:
        return None
    data = json.loads(value)
    return PublicLocation(
        latitude=float(data["latitude"]),
        longitude=float(data["longitude"]),
        approximate=bool(data.get("approximate", True)),
    )


def _bbox_json(bbox: Optional[BoundingBox]) -> Optional[str]:
    return json.dumps(bbox.to_dict()) if bbox else None


def _bbox(value: Optional[str]) -> Optional[BoundingBox]:
    if not value:
        return None
    data = json.loads(value)
    return BoundingBox(
        left=float(data["left"]),
        top=float(data["top"]),
        width=float(data["width"]),
        height=float(data["height"]),
        confidence=data.get("confidence"),
        uncertain=bool(data.get("uncertain", False)),
    )


class SQLiteRepository:
    def __init__(self, database: str | Path):
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.database, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._create_schema()

    def _connect(self) -> sqlite3.Connection:
        return self._connection

    def close(self) -> None:
        self._connection.close()

    def _ensure_column(
        self,
        connection: sqlite3.Connection,
        table: str,
        column: str,
        definition: str,
    ) -> None:
        columns = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _create_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS upload_sessions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    private_original_key TEXT,
                    sanitized_key TEXT,
                    created_at TEXT NOT NULL,
                    expires_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_upload_sessions_owner
                    ON upload_sessions(owner_id);

                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    category TEXT,
                    public_location TEXT,
                    image_key TEXT,
                    seeded INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    report_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    public_location TEXT,
                    description TEXT,
                    seeded INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pdf_export_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    incident_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    storage_ref TEXT,
                    download_url TEXT,
                    error_code TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pdf_exports_owner
                    ON pdf_export_jobs(owner_id);
                """
            )

            report_columns = {
                "observed_at": "TEXT",
                "submitted_at": "TEXT",
                "exact_sha256": "TEXT",
                "perceptual_hash": "TEXT",
                "private_storage_ref": "TEXT",
                "sanitized_storage_ref": "TEXT",
                "related_report_ids": "TEXT",
                "incident_id": "TEXT",
                "privacy_status": "TEXT NOT NULL DEFAULT 'pending'",
                "limitations": "TEXT",
            }
            for column, definition in report_columns.items():
                self._ensure_column(connection, "reports", column, definition)

            incident_columns = {
                "bbox": "TEXT",
                "category": "TEXT",
                "observed_at": "TEXT",
            }
            for column, definition in incident_columns.items():
                self._ensure_column(connection, "incidents", column, definition)

            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_reports_owner ON reports(owner_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_reports_hash ON reports(exact_sha256)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_owner ON incidents(owner_id)"
            )


class SQLiteUploadSessionRepository(SQLiteRepository, UploadSessionRepository):
    def create(self, session: UploadSessionRecord) -> UploadSessionRecord:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO upload_sessions (
                    id, owner_id, status, content_type, private_original_key,
                    sanitized_key, created_at, expires_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = CASE
                        WHEN upload_sessions.owner_id = excluded.owner_id
                        THEN excluded.status ELSE upload_sessions.status END,
                    content_type = excluded.content_type,
                    private_original_key = excluded.private_original_key,
                    sanitized_key = excluded.sanitized_key,
                    expires_at = excluded.expires_at,
                    updated_at = excluded.updated_at
                 WHERE upload_sessions.owner_id = excluded.owner_id
                """,
                (
                    session.id,
                    session.owner_id,
                    session.status,
                    session.content_type,
                    session.private_original_key,
                    session.sanitized_key,
                    _iso(session.created_at),
                    _iso(session.expires_at) if session.expires_at else None,
                    _iso(session.updated_at),
                ),
            )
        return self.get(session.id, session.owner_id)

    def get(self, session_id: str, owner_id: str) -> UploadSessionRecord:
        row = self._connect().execute(
            "SELECT * FROM upload_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("upload session not found")
        if row["owner_id"] != owner_id:
            raise ForbiddenError("upload session is not owned by this user")
        return self._from_row(row)

    def update(self, session: UploadSessionRecord, owner_id: str) -> UploadSessionRecord:
        if session.owner_id != owner_id:
            raise ForbiddenError("upload session is not owned by this user")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE upload_sessions
                SET status = ?, content_type = ?, private_original_key = ?,
                    sanitized_key = ?, expires_at = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    session.status,
                    session.content_type,
                    session.private_original_key,
                    session.sanitized_key,
                    _iso(session.expires_at) if session.expires_at else None,
                    _iso(session.updated_at),
                    session.id,
                    owner_id,
                ),
            )
            if cursor.rowcount == 0:
                raise NotFoundError("upload session not found")
        return self.get(session.id, owner_id)

    def delete(self, session_id: str, owner_id: str) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM upload_sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            )
            if cursor.rowcount == 0:
                existing = connection.execute(
                    "SELECT owner_id FROM upload_sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if existing is None:
                    raise NotFoundError("upload session not found")
                raise ForbiddenError("upload session is not owned by this user")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> UploadSessionRecord:
        return UploadSessionRecord(
            id=row["id"],
            owner_id=row["owner_id"],
            status=row["status"],
            content_type=row["content_type"],
            private_original_key=row["private_original_key"],
            sanitized_key=row["sanitized_key"],
            created_at=_utc(row["created_at"]),
            expires_at=_utc(row["expires_at"]) if row["expires_at"] else None,
            updated_at=_utc(row["updated_at"]),
        )


class SQLiteReportRepository(SQLiteRepository, ReportRepository):
    def create(self, report: Report) -> Report:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO reports (
                    id, owner_id, status, category, public_location, image_key,
                    seeded, created_at, updated_at, observed_at, submitted_at,
                    exact_sha256, perceptual_hash, private_storage_ref,
                    sanitized_storage_ref, related_report_ids, incident_id,
                    privacy_status, limitations
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = CASE WHEN reports.owner_id = excluded.owner_id
                        THEN excluded.status ELSE reports.status END,
                    category = excluded.category,
                    public_location = excluded.public_location,
                    image_key = excluded.image_key,
                    observed_at = excluded.observed_at,
                    submitted_at = excluded.submitted_at,
                    exact_sha256 = excluded.exact_sha256,
                    perceptual_hash = excluded.perceptual_hash,
                    private_storage_ref = excluded.private_storage_ref,
                    sanitized_storage_ref = excluded.sanitized_storage_ref,
                    related_report_ids = excluded.related_report_ids,
                    incident_id = excluded.incident_id,
                    privacy_status = excluded.privacy_status,
                    limitations = excluded.limitations,
                    seeded = excluded.seeded,
                    updated_at = excluded.updated_at
                 WHERE reports.owner_id = excluded.owner_id
                """,
                (
                    report.id,
                    report.owner_id,
                    ReportStatus(report.status).value,
                    report.category.value if report.category else None,
                    _location_json(report.public_location),
                    report.image_key,
                    1 if report.seeded else 0,
                    _iso(report.created_at),
                    _iso(report.updated_at),
                    _iso(report.observed_at),
                    _iso(report.submitted_at),
                    report.exact_sha256,
                    report.perceptual_hash,
                    report.private_storage_ref,
                    report.sanitized_storage_ref,
                    json.dumps(report.related_report_ids),
                    report.incident_id,
                    report.privacy_status.value,
                    json.dumps(report.limitations),
                ),
            )
        return self.get(report.id, report.owner_id)

    def seed(self, report: Report) -> Report:
        report.seeded = True
        return self.create(report)

    def get(self, report_id: str, owner_id: str) -> Report:
        row = self._connect().execute(
            "SELECT * FROM reports WHERE id = ?", (report_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("report not found")
        if row["owner_id"] != owner_id:
            raise ForbiddenError("report is not owned by this user")
        return self._from_row(row)

    def list_for_owner(self, owner_id: str) -> list[Report]:
        rows = self._connect().execute(
            "SELECT * FROM reports WHERE owner_id = ? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def update(self, report: Report, owner_id: str) -> Report:
        if report.owner_id != owner_id:
            raise ForbiddenError("report is not owned by this user")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE reports
                SET status = ?, category = ?, public_location = ?, image_key = ?,
                    observed_at = ?, submitted_at = ?, exact_sha256 = ?,
                    perceptual_hash = ?, private_storage_ref = ?,
                    sanitized_storage_ref = ?, related_report_ids = ?,
                    incident_id = ?, privacy_status = ?, limitations = ?,
                    seeded = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    ReportStatus(report.status).value,
                    report.category.value if report.category else None,
                    _location_json(report.public_location),
                    report.image_key,
                    _iso(report.observed_at),
                    _iso(report.submitted_at),
                    report.exact_sha256,
                    report.perceptual_hash,
                    report.private_storage_ref,
                    report.sanitized_storage_ref,
                    json.dumps(report.related_report_ids),
                    report.incident_id,
                    report.privacy_status.value,
                    json.dumps(report.limitations),
                    1 if report.seeded else 0,
                    _iso(report.updated_at),
                    report.id,
                    owner_id,
                ),
            )
            if cursor.rowcount == 0:
                raise NotFoundError("report not found")
        return self.get(report.id, owner_id)

    def delete(self, report_id: str, owner_id: str) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM reports WHERE id = ? AND owner_id = ?",
                (report_id, owner_id),
            )
            if cursor.rowcount == 0:
                existing = connection.execute(
                    "SELECT owner_id FROM reports WHERE id = ?", (report_id,)
                ).fetchone()
                if existing is None:
                    raise NotFoundError("report not found")
                raise ForbiddenError("report is not owned by this user")

    def seed(self, report: Report) -> Report:
        report.seeded = True
        return self.create(report)

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Report:
        related = json.loads(row["related_report_ids"]) if row["related_report_ids"] else []
        limitations = json.loads(row["limitations"]) if row["limitations"] else []
        return Report(
            id=row["id"],
            owner_id=row["owner_id"],
            status=ReportStatus(row["status"]),
            category=ReportCategory(row["category"]) if row["category"] else None,
            public_location=_location(row["public_location"]),
            image_key=row["image_key"],
            observed_at=_utc(row["observed_at"]) if row["observed_at"] else _utc(row["created_at"]),
            submitted_at=_utc(row["submitted_at"]) if row["submitted_at"] else _utc(row["created_at"]),
            exact_sha256=row["exact_sha256"],
            perceptual_hash=row["perceptual_hash"],
            private_storage_ref=row["private_storage_ref"],
            sanitized_storage_ref=row["sanitized_storage_ref"],
            related_report_ids=related,
            incident_id=row["incident_id"],
            privacy_status=PrivacyStatus(row["privacy_status"]),
            limitations=limitations,
            seeded=bool(row["seeded"]),
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
        )


class SQLiteIncidentRepository(SQLiteRepository, IncidentRepository):
    def create(self, incident: Incident) -> Incident:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO incidents (
                    id, owner_id, report_id, status, public_location, bbox,
                    category, description, observed_at, seeded, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = CASE WHEN incidents.owner_id = excluded.owner_id
                        THEN excluded.status ELSE incidents.status END,
                    public_location = excluded.public_location,
                    bbox = excluded.bbox,
                    category = excluded.category,
                    description = excluded.description,
                    observed_at = excluded.observed_at,
                    seeded = excluded.seeded,
                    updated_at = excluded.updated_at
                 WHERE incidents.owner_id = excluded.owner_id
                """,
                (
                    incident.id,
                    incident.owner_id,
                    incident.report_id,
                    incident.status,
                    _location_json(incident.public_location),
                    _bbox_json(incident.bbox),
                    getattr(incident, "category", None),
                    incident.description,
                    _iso(getattr(incident, "observed_at", incident.created_at)),
                    1 if incident.seeded else 0,
                    _iso(incident.created_at),
                    _iso(incident.updated_at),
                ),
            )
        return self.get(incident.id, incident.owner_id)

    def seed(self, incident: Incident) -> Incident:
        incident.seeded = True
        return self.create(incident)

    def get(self, incident_id: str, owner_id: str) -> Incident:
        row = self._connect().execute(
            "SELECT * FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("incident not found")
        if row["owner_id"] != owner_id:
            raise ForbiddenError("incident is not owned by this user")
        return self._from_row(row)

    def list_for_owner(self, owner_id: str) -> list[Incident]:
        rows = self._connect().execute(
            "SELECT * FROM incidents WHERE owner_id = ? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def update(self, incident: Incident, owner_id: str) -> Incident:
        if incident.owner_id != owner_id:
            raise ForbiddenError("incident is not owned by this user")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE incidents
                SET report_id = ?, status = ?, public_location = ?, bbox = ?,
                    category = ?, description = ?, observed_at = ?, seeded = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    incident.report_id,
                    incident.status,
                    _location_json(incident.public_location),
                    _bbox_json(incident.bbox),
                    getattr(incident, "category", None),
                    incident.description,
                    _iso(getattr(incident, "observed_at", incident.created_at)),
                    1 if incident.seeded else 0,
                    _iso(incident.updated_at),
                    incident.id,
                    owner_id,
                ),
            )
            if cursor.rowcount == 0:
                raise NotFoundError("incident not found")
        return self.get(incident.id, owner_id)

    def delete(self, incident_id: str, owner_id: str) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM incidents WHERE id = ? AND owner_id = ?",
                (incident_id, owner_id),
            )
            if cursor.rowcount == 0:
                existing = connection.execute(
                    "SELECT owner_id FROM incidents WHERE id = ?", (incident_id,)
                ).fetchone()
                if existing is None:
                    raise NotFoundError("incident not found")
                raise ForbiddenError("incident is not owned by this user")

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
        query = "SELECT * FROM incidents WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if status:
            query += " AND status = ?"
            params.append(status)
        if category:
            query += " AND category = ?"
            params.append(category)
        if start_time:
            query += " AND COALESCE(observed_at, created_at) >= ?"
            params.append(_iso(start_time))
        if end_time:
            query += " AND COALESCE(observed_at, created_at) <= ?"
            params.append(_iso(end_time))
        query += " ORDER BY created_at DESC"
        rows = self._connect().execute(query, params).fetchall()
        incidents = [self._from_row(row) for row in rows]
        if bbox:
            incidents = [item for item in incidents if item.bbox is not None]
        total = len(incidents)
        page = max(1, page)
        page_size = max(1, min(page_size, 100))
        offset = (page - 1) * page_size
        return incidents[offset:offset + page_size], Page(page, page_size, total)

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Incident:
        return Incident(
            id=row["id"],
            owner_id=row["owner_id"],
            report_id=row["report_id"],
            status=row["status"],
            public_location=_location(row["public_location"]),
            bbox=_bbox(row["bbox"]),
            description=row["description"],
            seeded=bool(row["seeded"]),
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
        )


class SQLitePDFExportRepository(SQLiteRepository, PDFExportRepository):
    def create(self, job: PDFExportJob) -> PDFExportJob:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pdf_export_jobs (
                    id, owner_id, incident_id, status, storage_ref,
                    download_url, error_code, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = CASE WHEN pdf_export_jobs.owner_id = excluded.owner_id
                        THEN excluded.status ELSE pdf_export_jobs.status END,
                    storage_ref = excluded.storage_ref,
                    download_url = excluded.download_url,
                    error_code = excluded.error_code,
                    updated_at = excluded.updated_at
                 WHERE pdf_export_jobs.owner_id = excluded.owner_id
                """,
                (
                    job.id,
                    job.owner_id,
                    job.incident_id,
                    job.status.value,
                    job.storage_ref,
                    job.download_url,
                    job.error_code,
                    _iso(job.created_at),
                    _iso(job.updated_at),
                ),
            )
        return self.get(job.id, job.owner_id)

    def get(self, job_id: str, owner_id: str) -> PDFExportJob:
        row = self._connect().execute(
            "SELECT * FROM pdf_export_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("PDF export job not found")
        if row["owner_id"] != owner_id:
            raise ForbiddenError("PDF export job is not owned by this user")
        return self._from_row(row)

    def update(self, job: PDFExportJob, owner_id: str) -> PDFExportJob:
        if job.owner_id != owner_id:
            raise ForbiddenError("PDF export job is not owned by this user")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE pdf_export_jobs
                SET status = ?, storage_ref = ?, download_url = ?, error_code = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    job.status.value,
                    job.storage_ref,
                    job.download_url,
                    job.error_code,
                    _iso(job.updated_at),
                    job.id,
                    owner_id,
                ),
            )
            if cursor.rowcount == 0:
                raise NotFoundError("PDF export job not found")
        return self.get(job.id, owner_id)

    def list_for_owner(self, owner_id: str) -> list[PDFExportJob]:
        rows = self._connect().execute(
            "SELECT * FROM pdf_export_jobs WHERE owner_id = ? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    @staticmethod
    def _from_row(row: sqlite3.Row) -> PDFExportJob:
        return PDFExportJob(
            id=row["id"],
            owner_id=row["owner_id"],
            incident_id=row["incident_id"],
            status=ExportStatus(row["status"]),
            storage_ref=row["storage_ref"],
            download_url=row["download_url"],
            error_code=row["error_code"],
            created_at=_utc(row["created_at"]),
            updated_at=_utc(row["updated_at"]),
        )
