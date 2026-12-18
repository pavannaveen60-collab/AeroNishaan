from uuid import uuid4
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Request, status
from ...services.image_validation import ImageValidationError, ImageValidationService
from ...services.privacy import PrivacyService
from ..dependencies import owner_id
from ...schemas import UploadCompleteResponse, UploadCreateRequest, UploadCreateResponse


router = APIRouter(prefix="/uploads", tags=["uploads"])
image_validation = ImageValidationService()
privacy = PrivacyService()


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_upload(
    request: Request,
    body: UploadCreateRequest = Body(default_factory=UploadCreateRequest),
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> UploadCreateResponse:
    x_owner_id = owner_id(request)
    upload_id = str(uuid4())
    key = f"uploads/{upload_id}/content"
    return UploadCreateResponse(
        id=upload_id,
        owner_id=x_owner_id,
        key=key,
        content_type=body.content_type,
    )


@router.put(
    "/{upload_id}/content",
    response_model=UploadCompleteResponse,
)
async def upload_content(
    upload_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
    content_type: str = Header("application/octet-stream", alias="content-type"),
) -> dict:
    x_owner_id = owner_id(request)
    content = await request.body()
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "upload content is required")

    try:
        UUID(upload_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid upload id") from exc

    try:
        validated = image_validation.validate(content)
    except ImageValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "status": "rejected",
                "message": str(exc),
                "reasons": exc.reasons,
            },
        ) from exc

    original_key = f"uploads/{upload_id}/original"
    sanitized_key = f"uploads/{upload_id}/sanitized"
    stored = request.app.state.storage.put(
        owner_id=x_owner_id,
        key=original_key,
        content=validated.normalized_bytes,
        content_type=validated.content_type,
    )
    privacy_result = privacy.sanitize(validated.normalized_bytes)
    sanitized = request.app.state.storage.put(
        owner_id=x_owner_id,
        key=sanitized_key,
        content=privacy_result.sanitized_bytes,
        content_type=privacy_result.content_type,
    )
    return {
        "id": upload_id,
        "owner_id": x_owner_id,
        "key": sanitized_key,
        "content_type": sanitized.content_type,
        "size": sanitized.size,
        "stored_at": sanitized.to_dict()["stored_at"],
        "status": "retake" if validated.status == "retake" else privacy_result.status,
        "image": validated.to_dict(),
        "privacy": privacy_result.to_dict(),
        "raw_exposed": False,
    }
