"""Opt-in, metadata-only community alerts. Private report APIs remain owner scoped."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..dependencies import owner_id
from ...ports.repositories import Incident, NotFoundError, ForbiddenError

router = APIRouter(prefix="/community-alerts", tags=["community-alerts"])
# A colon cannot occur in a valid owner identity (see dependencies.owner_id).
# Reuse the existing incidents table, but never mix these entries into user feeds.
ALERT_OWNER = ":aeronishaan:community-alerts:v1"
RADIUS_KM = 2
MAX_AGE = timedelta(hours=2)
CATEGORIES = frozenset({
    "fog", "mist", "smog", "haze", "smoke", "dust", "vehicle_smoke",
    "open_waste_burning", "industrial_emissions",
})


class LocationQuery(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


def distance_km(lat1, lon1, lat2, lon2):
    a, b = math.radians(lat1), math.radians(lat2)
    delta_lat = b - a
    delta_lon = math.radians(lon2 - lon1)
    h = math.sin(delta_lat / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(delta_lon / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(max(0, min(1, h))))


def category_of(report):
    return getattr(report.category, "value", report.category)


def eligible(report, now):
    status = getattr(report.status, "value", report.status)
    loc = report.public_location
    observed = report.observed_at
    return (
        not report.seeded and category_of(report) in CATEGORIES
        and status in {"review", "accepted"} and loc is not None
        and loc.approximate and -90 <= loc.latitude <= 90
        and -180 <= loc.longitude <= 180
        and now - MAX_AGE <= observed <= now + timedelta(minutes=2)
    )


def alert_id(report_id):
    return "community-alert-" + hashlib.sha256(report_id.encode()).hexdigest()


def owned_report(request, report_id, owner):
    try:
        return request.app.state.report_repository.get(report_id, owner)
    except (NotFoundError, ForbiddenError):
        raise HTTPException(404, "Report not found")


def read_completed_analysis(request, report, owner):
    try:
        result = json.loads(request.app.state.storage.get(owner, f"analysis/{report.id}.json"))
    except (FileNotFoundError, json.JSONDecodeError):
        return False
    return (
        isinstance(result, dict) and result.get("status") == "completed"
        and result.get("simulated") is False
        and result.get("category") == category_of(report)
        and result.get("relevance") != "irrelevant"
    )


@router.post("/publish/{report_id}")
async def publish_alert(report_id: str, request: Request):
    """The POST is a separate, explicit request by the report owner to share metadata."""
    owner = owner_id(request)
    report = owned_report(request, report_id, owner)
    now = datetime.now(timezone.utc)
    if not eligible(report, now) or not read_completed_analysis(request, report, owner):
        raise HTTPException(409, "Only recent, relevant, completed real observations can be shared.")
    repo = request.app.state.incident_repository
    key = alert_id(report.id)
    try:
        entry = repo.get(key, ALERT_OWNER)
    except NotFoundError:
        entry = Incident(
            id=key, owner_id=ALERT_OWNER, report_id=report.id,
            status="community_alert", public_location=report.public_location,
            description=json.dumps({"source_owner": owner, "category": category_of(report)}),
            created_at=now, updated_at=now,
        )
        try:
            repo.create(entry)
        except Exception:
            # DynamoDB conditional creation can race across tabs: only accept an
            # existing matching record; do not hide infrastructure failures.
            existing = repo.get(key, ALERT_OWNER)
            if (existing.report_id != report.id or existing.description != entry.description):
                raise
    else:
        entry.description = json.dumps({"source_owner": owner, "category": category_of(report)})
        entry.public_location = report.public_location
        entry.updated_at = now
        repo.update(entry, ALERT_OWNER)
    return {"shared": True, "expires_at": (report.observed_at + MAX_AGE).isoformat()}


@router.delete("/publish/{report_id}")
async def revoke_alert(report_id: str, request: Request):
    owner = owner_id(request)
    report = owned_report(request, report_id, owner)
    try:
        request.app.state.incident_repository.delete(alert_id(report.id), ALERT_OWNER)
    except NotFoundError:
        pass
    return {"shared": False}


@router.get("/publish/{report_id}")
async def alert_status(report_id: str, request: Request):
    owner = owner_id(request)
    report = owned_report(request, report_id, owner)
    try:
        entry = request.app.state.incident_repository.get(alert_id(report.id), ALERT_OWNER)
    except NotFoundError:
        return {"shared": False}
    return {"shared": eligible(report, datetime.now(timezone.utc)) and entry.status == "community_alert"}


@router.post("/nearby")
async def nearby_alerts(body: LocationQuery, request: Request):
    """Approximate viewer position is used only for this request, not saved."""
    owner = owner_id(request)
    now = datetime.now(timezone.utc)
    incident_repo = request.app.state.incident_repository
    report_repo = request.app.state.report_repository
    results = []
    for entry in incident_repo.list_for_owner(ALERT_OWNER):
        if (entry.status != "community_alert" or entry.created_at < now - MAX_AGE
                or not entry.public_location):
            continue
        loc = entry.public_location
        if distance_km(body.latitude, body.longitude, loc.latitude, loc.longitude) > RADIUS_KM:
            continue
        try:
            metadata = json.loads(entry.description or "{}")
            source = metadata["source_owner"]
            if source == owner:
                continue
            report = report_repo.get(entry.report_id, source)
        except (NotFoundError, ForbiddenError, KeyError, TypeError, json.JSONDecodeError):
            continue
        # Deleted, rejected, stale, or reclassified reports must not keep alerting.
        if not eligible(report, now) or category_of(report) != metadata.get("category"):
            continue
        loc = report.public_location
        distance = distance_km(body.latitude, body.longitude, loc.latitude, loc.longitude)
        if distance <= RADIUS_KM:
            results.append({
                "id": entry.id, "category": category_of(report),
                "distance_km": round(distance, 1),
                "observed_at": report.observed_at.isoformat(),
                "expires_at": (report.observed_at + MAX_AGE).isoformat(),
            })
    results.sort(key=lambda item: item["observed_at"], reverse=True)
    return {"radius_km": RADIUS_KM, "alerts": results[:20]}
