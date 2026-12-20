from fastapi import APIRouter, Header, HTTPException, Request, status
import json
import hashlib
from pydantic import BaseModel, Field
from uuid import UUID
from uuid import uuid4
from ...ports.repositories import ReportStatus, PrivacyStatus, ReportCategory, utc_now
from ..dependencies import owner_id

from ...ports.repositories import ForbiddenError, NotFoundError
from ...services.report_service import ReportService


router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
async def list_reports(
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> list[dict]:
    owner = owner_id(request)
    return [
        report_with_analysis(request, report, owner)
        for report in request.app.state.report_repository.list_for_owner(owner)
    ]


class ReportCreateRequest(BaseModel):
    upload_id: str = Field(min_length=1)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    privacy_approved: bool = False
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


def report_with_analysis(request: Request, report, owner: str) -> dict:
    data = public_report_dict(report)
    try:
        analysis = json.loads(request.app.state.storage.get(owner, f"analysis/{report.id}.json"))
        data["analysis"] = analysis if isinstance(analysis, dict) and analysis else None
    except (FileNotFoundError, json.JSONDecodeError):
        data["analysis"] = None
    return data


def exact_existing_report(store, owner, reports, digest):
    # The reports table is authoritative, unlike the duplicate index which can
    # contain deleted reports. Backfill comparison for legacy records without hashes.
    for candidate in sorted(reports, key=lambda r: r.created_at):
        if candidate.seeded or not candidate.image_key:
            continue
        saved = candidate.exact_sha256
        if not saved:
            prefix = candidate.image_key.rsplit("/", 1)[0]
            if not prefix.startswith("uploads/"):
                continue
            try:
                saved = hashlib.sha256(store.get(owner, f"{prefix}/original")).hexdigest()
            except FileNotFoundError:
                continue
        if saved == digest:
            return candidate
    return None


def duplicate_submission(request, report, owner):
    data = report_with_analysis(request, report, owner)
    data["duplicate_submission"] = True
    return data


async def run_report_analysis(request: Request, report, owner: str) -> dict | None:
    try:
        existing = json.loads(request.app.state.storage.get(owner, f"analysis/{report.id}.json"))
        if existing:
            return existing
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    provider = request.app.state.vision
    if provider is None:
        return None
    data = request.app.state.storage.get(owner, report.image_key)
    try:
        processing = json.loads(
            request.app.state.storage.get(owner, f"reports/{report.id}/processing")
        )
    except (FileNotFoundError, json.JSONDecodeError):
        processing = {}
    privacy = processing.get("privacy") or {}
    context = {}
    if report.public_location:
        try:
            from ...environment.weather import fetch_environment
            snapshot = await fetch_environment(
                report.public_location.latitude,
                report.public_location.longitude,
                "Approximate observation area",
            )
            context = {
                "temperature_c": snapshot.weather.temperature_c,
                "humidity_pct": snapshot.weather.relative_humidity_pct,
                "wind_speed_kmh": snapshot.weather.wind_speed_kmh,
                "visibility_m": snapshot.weather.visibility_m,
                "aqi_us": snapshot.aqi.aqi_us,
                "pm2_5_ugm3": snapshot.aqi.pm2_5_ugm3,
                "pm10_ugm3": snapshot.aqi.pm10_ugm3,
            }
        except Exception:
            context = {}
    metadata = {
        "rekognition_labels": privacy.get("rekognition_labels", []),
        "environmental_context": context,
    }
    try:
        analysis = provider.analyze(data, "image/jpeg", metadata)
    except TypeError:
        analysis = provider.analyze(data, "image/jpeg")

    report.category = ReportCategory.IRRELEVANT if analysis.relevance and analysis.relevance.value == "irrelevant" else analysis.category
    report.status = ReportStatus.REJECTED if report.category == ReportCategory.IRRELEVANT else ReportStatus.REVIEW
    report.updated_at = utc_now()
    report.limitations = ["Visual estimate only; not scientific verification.", "No public image released."]
    request.app.state.report_repository.update(report, owner)
    sources = list(analysis.sources)
    safe_analysis = {
        "category": report.category.value if report.category else None,
        "confidence": analysis.to_dict()["confidence"],
        "simulated": analysis.simulated,
        "sources": sources,
        "provider": "gemini" if any(str(source).startswith("gemini:") for source in sources) else ("bedrock" if sources else "aws_rekognition"),
        "model": next((str(source).split(":",1)[-1] for source in sources if str(source).startswith("gemini:")), next(iter(sources), None)),
        "status": "completed",
        "title": getattr(analysis, "human_title", None) or analysis.classification_reason or ("Environmental observation" if report.category else "Environmental analysis unavailable"),
        "summary": analysis.classification_reason,
        "visible_indicators": list(analysis.visible_indicators),
        "environmental_context": context,
        "relevance": analysis.relevance.value if analysis.relevance else None,
        "limitations": list(analysis.limitations),
        "timestamp": analysis.to_dict()["timestamp"],
    }
    request.app.state.storage.put(owner, f"analysis/{report.id}.json", json.dumps(safe_analysis).encode(), "application/json")
    if report.incident_id:
        try:
            incident = report_service(request).get_incident(report.incident_id, owner)
            incident.status = report.status.value
            incident.description = "AI-assisted observation; not scientifically verified."
            request.app.state.incident_repository.update(incident, owner)
        except (NotFoundError, ForbiddenError):
            pass
    return safe_analysis


@router.get("/{report_id}/image")
async def report_sanitized_image(
    report_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
):
    from fastapi import Response
    owner = owner_id(request)
    try:
        report = report_service(request).get_report(report_id, owner)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(403, str(exc)) from exc
    if not report.image_key:
        raise HTTPException(404, "Sanitized image unavailable")
    try:
        image = request.app.state.storage.get(owner, report.image_key)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Sanitized image unavailable") from exc
    return Response(
        image,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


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

    if (body.latitude is None) != (body.longitude is None):
        raise HTTPException(422, "Both coordinates are required together")
    store = request.app.state.storage
    key = f"uploads/{body.upload_id}/sanitized"
    if body.seeded and request.app.state.aws_enabled:
        raise HTTPException(400, "Seeded reports are local-only")
    if not body.seeded and not store.exists(x_owner_id, key):
        raise HTTPException(404, "Completed upload not found")
    service = report_service(request)
    image_digest = None
    likely_irrelevant = False
    if not body.seeded:
        existing = request.app.state.report_repository.list_for_owner(x_owner_id)
        same_upload = next((r for r in existing if r.image_key == key), None)
        if same_upload:
            return duplicate_submission(request, same_upload, x_owner_id)
        try:
            original = store.get(x_owner_id, f"uploads/{body.upload_id}/original")
            image_digest = hashlib.sha256(original).hexdigest()
        except FileNotFoundError:
            original = None
        if image_digest:
            match = exact_existing_report(store, x_owner_id, existing, image_digest)
            if match:
                # Keep the existing report intact. A reused image is not a new observation.
                # Discard only this unreferenced upload; never touch the canonical upload.
                for suffix in ("original", "sanitized", "session", "quality", "processing"):
                    try:
                        store.delete(x_owner_id, f"uploads/{body.upload_id}/{suffix}")
                    except Exception:
                        # The duplicate must still be rejected if cleanup is unavailable.
                        pass
                return duplicate_submission(request, match, x_owner_id)
    report = service.create_report(
        owner_id=x_owner_id,
        upload_id=body.upload_id,
        latitude=body.latitude,
        longitude=body.longitude,
        seeded=body.seeded,
    )
    if not body.seeded:
        try:
            quality = store.get(x_owner_id, f"uploads/{body.upload_id}/quality").decode()
        except FileNotFoundError:
            quality = "unknown"
        report.exact_sha256 = image_digest
        report.status = ReportStatus.RETAKE if quality == "retake" else ReportStatus.REVIEW
        report.privacy_status = PrivacyStatus.REVIEW
        report.limitations = ["Privacy review required; classification not performed."]
        likely_irrelevant = False
        try:
            processing = json.loads(store.get(x_owner_id, f"uploads/{body.upload_id}/processing"))
            relevance = (processing.get("privacy") or {}).get("environmental_relevance") or {}
            likely_irrelevant = relevance.get("status") == "likely_irrelevant"
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        if report.public_location and report.status == ReportStatus.REVIEW and not likely_irrelevant:
            incident = service.ensure_incident_from_report(report, x_owner_id, "Private observation awaiting review")
            report.incident_id = incident.id
        report = request.app.state.report_repository.update(report, x_owner_id)
    response = public_report_dict(report)
    duplicate = None
    try:
        image_bytes = request.app.state.storage.get(
            x_owner_id,
            f"uploads/{body.upload_id}/original",
        )
        duplicate = request.app.state.duplicate_detection.detect(
            owner_id=x_owner_id,
            observation_id=str(uuid4()),
            report_id=report.id,
            image_bytes=image_bytes,
            latitude=report.public_location.latitude if report.public_location else None,
            longitude=report.public_location.longitude if report.public_location else None,
        )
    except (FileNotFoundError, RuntimeError, ValueError):
        duplicate = None
    response["duplicate"] = (duplicate.to_dict() | {"status": "detected"} if hasattr(duplicate, "to_dict") else
                             ({"status": "local_only", "independent_count_increment": 0} if duplicate else {
        "is_duplicate": False,
        "match_type": None,
        "canonical_observation_id": None,
        "perceptual_distance": None,
        "independent_count_increment": 0,
        "status": "unavailable",
    }))
    try:
        upload_processing = store.get(x_owner_id, f"uploads/{body.upload_id}/processing")
        processing = json.loads(upload_processing)
    except (FileNotFoundError, json.JSONDecodeError):
        processing = {}
    processing["duplicate"] = response["duplicate"]
    store.put(
        x_owner_id,
        f"reports/{report.id}/processing",
        json.dumps(processing).encode(),
        "application/json",
    )
    automatic_analysis = None
    if body.privacy_approved and not likely_irrelevant and report.status != ReportStatus.RETAKE:
        privacy = processing.get("privacy") or {}
        uncertain_count = privacy.get("uncertain_count")
        if uncertain_count not in (None, 0):
            automatic_analysis = None
        else:
            try:
                automatic_analysis = await run_report_analysis(request, report, x_owner_id)
            except Exception:
                automatic_analysis = None
    if automatic_analysis:
        response.update(public_report_dict(report))
        response["analysis"] = automatic_analysis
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
    data = report_with_analysis(request, report, x_owner_id)
    try:
        data["processing"] = json.loads(
            request.app.state.storage.get(x_owner_id, f"reports/{report.id}/processing")
        )
    except (FileNotFoundError, json.JSONDecodeError):
        try:
            upload_id = report.image_key.split("/")[1] if report.image_key else ""
            data["processing"] = json.loads(
                request.app.state.storage.get(x_owner_id, f"uploads/{upload_id}/processing")
            )
        except (FileNotFoundError, json.JSONDecodeError, IndexError):
            data["processing"] = {}
    return data


@router.post("/{report_id}/pdf")
async def report_pdf(report_id: str, request: Request):
    # Resolve the actual incident belonging to the owner-authorized report.
    # Never substitute report_id for incident_id.
    from .incidents import incident_pdf
    owner = owner_id(request)
    service = report_service(request)
    try:
        report = service.get_report(report_id, owner)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(403, str(exc)) from exc
    if report.incident_id:
        try:
            incident = service.get_incident(report.incident_id, owner)
            if incident.report_id == report.id:
                return await incident_pdf(incident.id, request)
        except (NotFoundError, ForbiddenError):
            pass
    incident = next((i for i in service.list_incidents(owner) if i.report_id == report.id), None)
    if incident is None:
        raise HTTPException(409, "Evidence PDF is unavailable: this report has no linked map observation.")
    return await incident_pdf(incident.id, request)


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_report(
    report_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
) -> None:
    x_owner_id = owner_id(request)
    try:
        service = report_service(request)
        report = service.get_report(report_id, x_owner_id)
        if report.incident_id:
            request.app.state.incident_repository.delete(report.incident_id, x_owner_id)
        service.delete_report(report_id, x_owner_id)
        if report.image_key:
            prefix = report.image_key.rsplit("/", 1)[0]
            for suffix in ("original", "sanitized", "session", "quality", "processing"):
                try:
                    request.app.state.storage.delete(x_owner_id, f"{prefix}/{suffix}")
                except FileNotFoundError:
                    pass
        try:
            request.app.state.storage.delete(x_owner_id, f"reports/{report.id}/processing")
        except FileNotFoundError:
            pass
        try:
            request.app.state.storage.delete(x_owner_id, f"analysis/{report.id}.json")
        except FileNotFoundError:
            pass
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


class ReviewRequest(BaseModel):
    privacy_approved: bool = False


@router.post("/{report_id}/analyze")
async def analyze_report(report_id: str, body: ReviewRequest, request: Request):
    owner = owner_id(request)
    service = report_service(request)
    try:
        report = service.get_report(report_id, owner)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(403, str(exc)) from exc
    if not body.privacy_approved:
        raise HTTPException(400, "Inspect the redacted candidate and confirm it contains no identifying details")
    if report.status == ReportStatus.RETAKE or report.seeded:
        raise HTTPException(400, "A new usable photo is required")
    try:
        existing = json.loads(request.app.state.storage.get(owner, f"analysis/{report.id}.json"))
        if existing:
            return {**public_report_dict(report), "analysis": existing}
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    provider = request.app.state.vision
    if provider is None:
        raise HTTPException(503, "AI unavailable; observation remains in review")
    try:
        data = request.app.state.storage.get(owner, report.image_key)
        try:
            processing = json.loads(
                request.app.state.storage.get(owner, f"reports/{report.id}/processing")
            )
        except (FileNotFoundError, json.JSONDecodeError):
            processing = {}
        privacy = processing.get("privacy") or {}
        context = {}
        if report.public_location:
            try:
                from ...environment.weather import fetch_environment
                snapshot = await fetch_environment(
                    report.public_location.latitude,
                    report.public_location.longitude,
                    "Approximate observation area",
                )
                context = {
                    "temperature_c": snapshot.weather.temperature_c,
                    "humidity_pct": snapshot.weather.relative_humidity_pct,
                    "wind_speed_kmh": snapshot.weather.wind_speed_kmh,
                    "visibility_m": snapshot.weather.visibility_m,
                    "aqi_us": snapshot.aqi.aqi_us,
                    "pm2_5_ugm3": snapshot.aqi.pm2_5_ugm3,
                    "pm10_ugm3": snapshot.aqi.pm10_ugm3,
                }
            except Exception:
                context = {}
        vision_metadata = {
            "rekognition_labels": privacy.get("rekognition_labels", []),
            "environmental_context": context,
        }
        try:
            analysis = provider.analyze(data, "image/jpeg", vision_metadata)
        except TypeError:
            analysis = provider.analyze(data, "image/jpeg")
    except Exception as exc:
        raise HTTPException(503, "AI unavailable; observation remains in review") from exc
    report.category = ReportCategory.IRRELEVANT if analysis.relevance and analysis.relevance.value == "irrelevant" else analysis.category
    report.status = ReportStatus.REJECTED if report.category == ReportCategory.IRRELEVANT else ReportStatus.REVIEW
    report.updated_at = utc_now()
    report.limitations = ["Visual estimate only; not scientific verification.", "No public image released."]
    request.app.state.report_repository.update(report, owner)
    safe_analysis = {
        "category": report.category.value if report.category else None,
        "confidence": analysis.to_dict()["confidence"],
        "simulated": analysis.simulated,
        "sources": list(analysis.sources),
        "provider": (
            "bedrock" if any(str(source).startswith("amazon.") or ":" in str(source) and "nova" in str(source) for source in analysis.sources)
            else "gemini" if any(str(source).startswith("gemini:") for source in analysis.sources)
            else "aws_rekognition"
        ),
        "model": next((str(source).split(":",1)[-1] for source in analysis.sources if str(source).startswith("gemini:")), next(iter(analysis.sources), None)),
        "status": "completed",
        "title": getattr(analysis, "human_title", None) or analysis.classification_reason or ("Environmental observation" if report.category else "Environmental analysis unavailable"),
        "summary": analysis.classification_reason,
        "visible_indicators": list(analysis.visible_indicators),
        "environmental_context": context,
        "relevance": analysis.relevance.value if analysis.relevance else None,
        "limitations": list(analysis.limitations),
        "timestamp": analysis.to_dict()["timestamp"],
    }
    request.app.state.storage.put(owner, f"analysis/{report.id}.json", json.dumps(safe_analysis).encode(), "application/json")
    if report.incident_id:
        incident = service.get_incident(report.incident_id, owner)
        incident.status = report.status.value
        incident.description = "AI-assisted observation; not scientifically verified."
        request.app.state.incident_repository.update(incident, owner)
    return {**public_report_dict(report), "analysis": safe_analysis}


# Separate, opt-in metadata-only community feed.
from .community_alerts import router as community_alerts_router
router.include_router(community_alerts_router)
