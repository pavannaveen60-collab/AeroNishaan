from fastapi import APIRouter, Header, HTTPException, Request, status, Query, Response
from datetime import datetime, timezone
import json
import base64
import hashlib
from ...evidence.pdf_builder import generate_evidence_pdf
from ...evidence.schemas import EvidencePDFRequest
from ...environment.schemas import EnvironmentSnapshot, WeatherSnapshot, AQISnapshot
from ...environment.weather import fetch_environment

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
        data = incident_dict(request, incident, x_owner_id)
        if (
            data["status"] == "rejected"
            or data["report_status"] == "rejected"
            or data["category"] == "irrelevant"
        ):
            continue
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
    return incident_dict(request, incident, x_owner_id)


def incident_dict(request, incident, owner):
    import json
    data = incident.to_dict()
    report = report_service(request).get_report(incident.report_id, owner)
    data["category"] = report.category.value if report.category else "unclear"
    data["report_id"] = report.id
    data["report_status"] = getattr(report.status, "value", report.status)
    try:
        data["processing"] = json.loads(
            request.app.state.storage.get(owner, f"reports/{report.id}/processing")
        )
    except (FileNotFoundError, json.JSONDecodeError):
        try:
            upload_id = report.image_key.split("/")[1] if report.image_key else ""
            data["processing"] = json.loads(
                request.app.state.storage.get(owner, f"uploads/{upload_id}/processing")
            )
        except (FileNotFoundError, json.JSONDecodeError, IndexError):
            data["processing"] = {}
    data["analysis"] = None
    try:
        data["analysis"] = json.loads(request.app.state.storage.get(owner, f"analysis/{report.id}.json"))
    except FileNotFoundError:
        pass
    return data


@router.post("/{incident_id}/pdf")
async def incident_pdf(incident_id: str, request: Request):
    owner = owner_id(request)
    service = report_service(request)
    try:
        incident = service.get_incident(incident_id, owner)
        report = service.get_report(incident.report_id, owner)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(403, str(exc)) from exc
    if not incident.public_location:
        raise HTTPException(422, "Observation has no approximate location")
    loc = incident.public_location
    # Current conditions are context only, never historical proof.
    try:
        if abs((datetime.now(timezone.utc) - report.observed_at).total_seconds()) > 3600:
            raise ValueError("Time-matched context unavailable")
        env = await fetch_environment(loc.latitude, loc.longitude, "Approximate observation area")
        env.weather.forecast_precipitation_mm = None
        env.weather.forecast_visibility_m = None
        env.aqi.forecast_pm2_5_ugm3 = None
        env.aqi.forecast_aqi_us = None
    except Exception:
        env = EnvironmentSnapshot(latitude=loc.latitude, longitude=loc.longitude,
            weather=WeatherSnapshot(source="Unavailable", missing_fields=["Weather"]),
            aqi=AQISnapshot(source="Unavailable", missing_fields=["Air quality"]),
            corroboration_notes=["No time-matched readings available"])
    # Current readings are contextual only. No category-specific corroboration
    # score is calculated by this export route; zero would imply a real result.
    missing_context = env.weather.source == "Unavailable" and env.aqi.source == "Unavailable"
    env.corroboration_notes = ["No independent scientific verification; environmental data is context only."]
    if missing_context:
        env.corroboration_notes.append("No time-matched readings available.")
    details = incident_dict(request, incident, owner)
    analysis = details.get("analysis") or {}
    processing = details.get("processing") or {}
    privacy = processing.get("privacy") or {}
    if not isinstance(privacy, dict):
        privacy = {}
    duplicate = processing.get("duplicate") or {}
    if not isinstance(duplicate, dict):
        duplicate = {}

    privacy_status = getattr(report.privacy_status, "value", report.privacy_status)
    privacy_parts = [f"Report privacy status: {privacy_status.replace('_', ' ').title()}" if isinstance(privacy_status, str) else "Report privacy status unavailable"]
    for key, label in (("faces_redacted", "face regions redacted"),
                       ("text_regions_redacted", "text regions redacted"),
                       ("uncertain_count", "uncertain regions")):
        value = privacy.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            privacy_parts.append(f"{value} {label}")
    masked_count = privacy.get("masked_count")
    if isinstance(masked_count, int) and not isinstance(masked_count, bool) and masked_count >= 0:
        privacy_parts.append(f"{masked_count} masked regions in total")
    if len(privacy_parts) == 1:
        privacy_parts.append("Redaction counts unavailable")
    if privacy.get("requires_review") or privacy.get("needs_review") or privacy_status == "review":
        privacy_parts.append("Review required")
    privacy_summary = "; ".join(privacy_parts) + "."

    # A missing/unavailable duplicate check is not a negative match.
    duplicate_status = duplicate.get("status")
    if duplicate_status == "unavailable" or duplicate_status is None:
        duplicate_summary = "Check unavailable."
    elif duplicate.get("is_duplicate") is True:
        match = duplicate.get("match_type")
        duplicate_summary = "Duplicate match reported" + (f" ({str(match).replace('_', ' ')})" if match else "") + "."
    elif duplicate_status == "detected" and duplicate.get("is_duplicate") is False:
        duplicate_summary = "No duplicate match found in recorded check."
    elif duplicate_status == "local_only":
        duplicate_summary = "Local check only; match details unavailable."
    else:
        duplicate_summary = "Recorded check outcome unavailable."

    note = "Private observation for review; not independently verified. Original uploads are excluded."
    simulated = bool(analysis.get("simulated") or report.seeded)
    # Only the known sanitized review key is eligible. Do not fetch an original
    # key, and do not export a candidate with explicitly uncertain redactions.
    image_b64 = image_hash = None
    key = report.image_key or ""
    uncertain = privacy.get("uncertain_count")
    if key.startswith("uploads/") and key.endswith("/sanitized") and not (isinstance(uncertain, int) and uncertain > 0):
        try:
            candidate = request.app.state.storage.get(owner, key)
            image_b64 = base64.b64encode(candidate).decode("ascii")
            image_hash = hashlib.sha256(candidate).hexdigest()
        except Exception:
            note += " Stored review candidate unavailable."
    else:
        note += " Image excluded: no eligible sanitized candidate or uncertain regions remain."

    # Never invent a city or provider. Older reports may lack both.
    location_label = getattr(report, "location_label", None) or getattr(incident, "location_label", None) or "Approximate observation area"
    confidence = analysis.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
        confidence = None
    limitations = analysis.get("limitations") or []
    if not isinstance(limitations, list):
        limitations = []
    stored_hash = getattr(report, "exact_sha256", None)
    if not isinstance(stored_hash, str) or len(stored_hash) != 64 or any(c not in "0123456789abcdefABCDEF" for c in stored_hash):
        stored_hash = None
    status_value = getattr(report.status, "value", report.status)
    body = EvidencePDFRequest(
        incident_id=incident.id, latitude=loc.latitude, longitude=loc.longitude,
        location_label=location_label, reported_at=report.observed_at,
        category=report.category.value if report.category else "unclear",
        reporter_note=note, image_b64=image_b64, image_sha256=image_hash,
        submitted_sha256=stored_hash, ai_confidence=confidence,
        ai_provider=analysis.get("provider"), ai_model=analysis.get("model"),
        ai_summary=analysis.get("summary"),
        ai_limitations=[str(item) for item in limitations],
        analysis_status=(str(analysis.get("status") or "Recorded analysis").replace("_", " ").title() if analysis else "Unavailable"),
        privacy_summary=privacy_summary, duplicate_summary=duplicate_summary,
        review_status=str(status_value).replace("_", " ").title(),
        is_simulated_analysis=simulated, corroboration_available=False,
    )
    pdf, meta = generate_evidence_pdf(body, env, persist=False)
    request.app.state.storage.put(owner, f"exports/{meta.export_id}.pdf", pdf, "application/pdf")
    request.app.state.storage.put(owner, f"exports/{meta.export_id}.json", json.dumps({"report_id": report.id}).encode(), "application/json")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="aeronishaan-{incident.id}.pdf"',
        "X-Export-ID": meta.export_id, "Cache-Control": "no-store"})
