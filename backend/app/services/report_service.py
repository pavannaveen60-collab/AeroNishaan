from datetime import datetime
from uuid import uuid4

from ..ports.repositories import (
    ForbiddenError,
    Incident,
    IncidentRepository,
    PublicLocation,
    Report,
    ReportCategory,
    ReportRepository,
    ReportStatus,
    approximate_public_location,
)


class ReportService:
    def __init__(
        self,
        report_repository: ReportRepository,
        incident_repository: IncidentRepository,
    ):
        self.report_repository = report_repository
        self.incident_repository = incident_repository

    def create_report(
        self,
        owner_id: str,
        upload_id: str,
        latitude: float | None = None,
        longitude: float | None = None,
        seeded: bool = False,
    ) -> Report:
        public_location = None
        if latitude is not None and longitude is not None:
            public_location = approximate_public_location(latitude, longitude)

        report = Report(
            id=str(uuid4()),
            owner_id=owner_id,
            status=ReportStatus.QUEUE,
            category=None,
            public_location=public_location,
            image_key=f"uploads/{upload_id}/sanitized",
            seeded=seeded,
        )
        return self.report_repository.seed(report) if seeded else self.report_repository.create(report)

    def get_report(self, report_id: str, owner_id: str) -> Report:
        return self.report_repository.get(report_id, owner_id)

    def delete_report(self, report_id: str, owner_id: str) -> None:
        self.report_repository.delete(report_id, owner_id)

    def list_incidents(self, owner_id: str) -> list[Incident]:
        return self.incident_repository.list_for_owner(owner_id)

    def get_incident(self, incident_id: str, owner_id: str) -> Incident:
        return self.incident_repository.get(incident_id, owner_id)

    def ensure_incident_from_report(
        self,
        report: Report,
        owner_id: str,
        description: str | None = None,
    ) -> Incident:
        try:
            existing = [
                incident
                for incident in self.incident_repository.list_for_owner(owner_id)
                if incident.report_id == report.id
            ]
        except Exception:
            existing = []
        if existing:
            return existing[0]

        incident = Incident(
            id=str(uuid4()),
            owner_id=owner_id,
            report_id=report.id,
            status="review",
            public_location=report.public_location,
            description=description,
            seeded=report.seeded,
        )
        return self.incident_repository.create(incident)
