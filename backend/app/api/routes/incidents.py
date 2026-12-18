from fastapi import APIRouter, Header, HTTPException, Request, status, Query

from ...ports.repositories import ForbiddenError, NotFoundError
from ...services.report_service import ReportService
from ..dependencies import owner_id


router = APIRouter(prefix="/incidents", tags=["incidents"])


def report_service(request: Request) -> ReportService:
    return ReportService(
        request.app.state.report_repository,
        request.app.state.incident_repository,
    )


@router.get("")
async def list_incidents(
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
    status_filter: str | None = Query(None, alias="status"),
    min_latitude: float | None = Query(None),
    max_latitude: float | None = Query(None),
    min_longitude: float | None = Query(None),
    max_longitude: float | None = Query(None),
) -> list[dict]:
    x_owner_id = owner_id(request)
    incidents = report_service(request).list_incidents(x_owner_id)
    filtered = []
    for incident in incidents:
        data = incident.to_dict()
        if status_filter and data["status"] != status_filter:
            continue
        location = data["public_location"]
        if location:
            latitude = location["latitude"]
            longitude = location["longitude"]
            if min_latitude is not None and latitude < min_latitude:
                continue
            if max_latitude is not None and latitude > max_latitude:
                continue
            if min_longitude is not None and longitude < min_longitude:
                continue
            if max_longitude is not None and longitude > max_longitude:
                continue
        elif any(
            value is not None
            for value in (
                min_latitude,
                max_latitude,
                min_longitude,
                max_longitude,
            )
        ):
            continue
        filtered.append(data)
    return filtered


@router.get("/{incident_id}")
async def get_incident(
    incident_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> dict:
    x_owner_id = owner_id(request)
    try:
        incident = report_service(request).get_incident(incident_id, x_owner_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return incident.to_dict()


@router.post("/{incident_id}/pdf")
async def incident_pdf(
    incident_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> dict:
    x_owner_id = owner_id(request)
    try:
        report_service(request).get_incident(incident_id, x_owner_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc

    raise HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "status": "unavailable",
            "incident_id": incident_id,
            "message": "PDF generation module is not wired",
            "seeded": False,
            "data_sources": [],
            "timestamp": None,
        },
    )
