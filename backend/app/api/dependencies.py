from fastapi import HTTPException, Request, status

from ..ports.repositories import IncidentRepository, ReportRepository
from ..ports.storage import StoragePort
from ..ports.vision import VisionPort


def owner_id(request: Request) -> str:
    if request.app.state.auth_enabled:
        authorization = request.headers.get("authorization", "")
        if not authorization.startswith("Bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authorization bearer token is required")
        subject = authorization.removeprefix("Bearer ").strip()
        if not subject:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authorization bearer subject is required")
        return subject

    value = request.headers.get("x-owner-id")
    if not value:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "x-owner-id header is required")
    return value


def storage(request: Request) -> StoragePort:
    return request.app.state.storage


def reports(request: Request) -> ReportRepository:
    return request.app.state.report_repository


def incidents(request: Request) -> IncidentRepository:
    return request.app.state.incident_repository


def vision(request: Request) -> VisionPort | None:
    return getattr(request.app.state, "vision", None)
