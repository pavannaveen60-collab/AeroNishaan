from uuid import uuid4
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Request, Response, status
import hashlib
import json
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
    request.app.state.storage.put(x_owner_id, f"uploads/{upload_id}/session", b"created", "text/plain")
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

    store = request.app.state.storage
    if not store.exists(x_owner_id, f"uploads/{upload_id}/session"):
        raise HTTPException(404, "Upload session not found")
    if store.exists(x_owner_id, f"uploads/{upload_id}/sanitized"):
        raise HTTPException(409, "Upload already completed; create a new session")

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
    try:
        from imagehash import phash
        from PIL import Image, ImageOps
        from io import BytesIO
        with Image.open(BytesIO(validated.normalized_bytes)) as normalized:
            perceptual_hash = str(phash(ImageOps.exif_transpose(normalized).convert("RGB"), hash_size=8))
    except Exception:
        perceptual_hash = None
    integrity = {
        "status": "integrity_checked",
        "sha256": hashlib.sha256(validated.normalized_bytes).hexdigest(),
        "perceptual_hash": perceptual_hash,
        "provenance": "unverified",
        "authenticity": "authenticity_unverified",
        "limitations": [
            "A valid file and hash do not prove real-world event authenticity.",
            "C2PA provenance verification is unavailable.",
        ],
    }
    privacy_result = privacy.sanitize(validated.normalized_bytes)
    candidate = privacy_result.sanitized_bytes
    privacy_metadata = privacy_result.to_dict()
    if request.app.state.aws_enabled:
        from backend.aws_integration.rekognition import protect_image
        try:
            rekognition = protect_image(validated.normalized_bytes)
            candidate = rekognition["image_bytes"]
            privacy_metadata = {
                **privacy_metadata,
                "width": privacy_result.width,
                "height": privacy_result.height,
                "masked_count": rekognition["faces_redacted"] + rekognition["text_regions_redacted"],
                "face_count": rekognition["faces_redacted"],
                "text_region_count": rekognition["text_regions_redacted"],
                "status": "review",
                "needs_review": True,
                "rekognition_labels": rekognition.get("labels", []),
                "environmental_relevance": rekognition.get("relevance", {}),
            }
        except Exception as exc:
            raise HTTPException(503, "Privacy service unavailable; no image was released") from exc
    sanitized = request.app.state.storage.put(
        owner_id=x_owner_id,
        key=sanitized_key,
        content=candidate,
        content_type=privacy_result.content_type,
    )
    store.put(x_owner_id, f"uploads/{upload_id}/quality", validated.status.encode(), "text/plain")
    store.put(
        x_owner_id,
        f"uploads/{upload_id}/processing",
        json.dumps({"privacy": privacy_metadata, "integrity": integrity}).encode(),
        "application/json",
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
        "privacy": privacy_metadata,
        "integrity": integrity,
        "raw_exposed": False,
    }

@router.get("/{upload_id}/review")
async def review_image(upload_id: str, request: Request):
    owner = owner_id(request)
    try:
        UUID(upload_id)
        image = request.app.state.storage.get(owner, f"uploads/{upload_id}/sanitized")
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Review candidate not found")
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
