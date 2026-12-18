from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from uuid import UUID
from uuid import uuid4
from ..dependencies import owner_id

from ...ports.repositories import ForbiddenError, NotFoundError
from ...services.report_service import ReportService


router = APIRouter(prefix="/reports", tags=["reports"])


class ReportCreateRequest(BaseModel):
    upload_id: str = Field(min_length=1)
    latitude: float | None = None
    longitude: float | None = None
    seeded: bool = False


def report_service(request: Request) -> ReportService:
    return ReportService(
        request.app.state.report_repository,
        request.app.state.incident_repository,
    )


def public_report_dict(report) -> dict:
    data = report.to_dict()
    for private_field in (
        "private_storage_ref",
        "exact_sha256",
        "perceptual_hash",
    ):
        data.pop(private_field, None)
    return data


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_report(
    body: ReportCreateRequest,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> dict:
    x_owner_id = owner_id(request)
    try:
        UUID(body.upload_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid upload id") from exc

    service = report_service(request)
    report = service.create_report(
        owner_id=x_owner_id,
        upload_id=body.upload_id,
        latitude=body.latitude,
        longitude=body.longitude,
        seeded=body.seeded,
    )
    response = public_report_dict(report)
    response["status"] = "queued"
    response["image_key"] = f"uploads/{body.upload_id}/sanitized"
    duplicate = None
    try:
        image_bytes = request.app.state.storage.get(
            x_owner_id,
            f"uploads/{body.upload_id}/sanitized",
        )
        duplicate = request.app.state.duplicate_detection.detect(
            observation_id=str(uuid4()),
            report_id=report.id,
            image_bytes=image_bytes,
            latitude=body.latitude,
            longitude=body.longitude,
        )
    except (FileNotFoundError, RuntimeError, ValueError):
        duplicate = None
    response["duplicate"] = duplicate.to_dict() if duplicate else {
        "is_duplicate": False,
        "match_type": None,
        "canonical_observation_id": None,
        "perceptual_distance": None,
        "independent_count_increment": 0,
        "status": "unavailable",
    }
    return response


@router.get("/{report_id}")
async def get_report(
    report_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> dict:
    x_owner_id = owner_id(request)
    try:
        report = report_service(request).get_report(report_id, x_owner_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return public_report_dict(report)


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_report(
    report_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> None:
    x_owner_id = owner_id(request)
    try:
        report_service(request).delete_report(report_id, x_owner_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
