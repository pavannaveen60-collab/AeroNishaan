# backend/app/environment/clustering.py
# Nearby incident clustering by location + time.
# Used by GET /api/v1/incidents and embedded in evidence PDFs.

from __future__ import annotations
import math
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from typing import Any

from ..core.config import get_settings


@dataclass
class IncidentPoint:
    """
    Minimal incident representation for clustering.
    Mukunda's incident model maps to this by calling IncidentPoint.from_incident().
    """

    incident_id: str
    latitude: float
    longitude: float
    reported_at: datetime
    category: str = "unknown"
    # extra fields passed through unchanged
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_incident(cls, incident: dict[str, Any]) -> "IncidentPoint":
        """
        Convert Mukunda's incident dict / ORM row to an IncidentPoint.
        Expected keys: id, latitude, longitude, reported_at (ISO-8601), category.
        """
        ts = incident.get("reported_at") or incident.get("created_at") or datetime.now(timezone.utc)
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        return cls(
            incident_id=str(incident["id"]),
            latitude=float(incident["latitude"]),
            longitude=float(incident["longitude"]),
            reported_at=ts,
            category=incident.get("category", "unknown"),
            meta={k: v for k, v in incident.items() if k not in {"id", "latitude", "longitude", "reported_at", "category"}},
        )


@dataclass
class IncidentCluster:
    cluster_id: str
    incidents: list[IncidentPoint] = field(default_factory=list)
    centroid_lat: float = 0.0
    centroid_lon: float = 0.0
    earliest: datetime | None = None
    latest: datetime | None = None
    dominant_category: str = "unknown"

    @property
    def count(self) -> int:
        return len(self.incidents)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "count": self.count,
            "centroid_lat": round(self.centroid_lat, 5),
            "centroid_lon": round(self.centroid_lon, 5),
            "earliest": self.earliest.isoformat() if self.earliest else None,
            "latest": self.latest.isoformat() if self.latest else None,
            "dominant_category": self.dominant_category,
            "incident_ids": [p.incident_id for p in self.incidents],
        }


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def cluster_incidents(
    incidents: list[IncidentPoint],
    radius_km: float | None = None,
    time_window_hours: int | None = None,
) -> list[IncidentCluster]:
    """
    Single-pass greedy clustering: group incidents within `radius_km` of each
    other AND within `time_window_hours` of each other into one cluster.

    Deterministic: stable output for the same input order.
    Not DBSCAN; suitable for the small incident volumes AeroNishaan handles.
    """
    settings = get_settings()
    radius_km = radius_km if radius_km is not None else settings.CLUSTER_RADIUS_KM
    window = timedelta(
        hours=time_window_hours if time_window_hours is not None else settings.CLUSTER_TIME_WINDOW_HOURS
    )

    clusters: list[IncidentCluster] = []
    assigned: set[str] = set()

    for point in sorted(incidents, key=lambda p: p.reported_at):
        if point.incident_id in assigned:
            continue

        cluster = IncidentCluster(
            cluster_id=f"C-{point.incident_id}",
            incidents=[point],
        )
        assigned.add(point.incident_id)

        for candidate in incidents:
            if candidate.incident_id in assigned:
                continue
            dist = _haversine_km(point.latitude, point.longitude, candidate.latitude, candidate.longitude)
            time_diff = abs(point.reported_at - candidate.reported_at)
            if dist <= radius_km and time_diff <= window:
                cluster.incidents.append(candidate)
                assigned.add(candidate.incident_id)

        # Compute centroid and time range
        lats = [p.latitude for p in cluster.incidents]
        lons = [p.longitude for p in cluster.incidents]
        cluster.centroid_lat = sum(lats) / len(lats)
        cluster.centroid_lon = sum(lons) / len(lons)
        times = [p.reported_at for p in cluster.incidents]
        cluster.earliest = min(times)
        cluster.latest = max(times)

        # Dominant category by frequency
        cats: dict[str, int] = {}
        for p in cluster.incidents:
            cats[p.category] = cats.get(p.category, 0) + 1
        cluster.dominant_category = max(cats, key=lambda k: cats[k])

        clusters.append(cluster)

    return clusters


def find_nearby_incidents(
    lat: float,
    lon: float,
    incidents: list[IncidentPoint],
    radius_km: float | None = None,
    time_window_hours: int | None = None,
    reference_time: datetime | None = None,
) -> list[IncidentPoint]:
    """
    Return incidents within `radius_km` and `time_window_hours` of a reference
    point and time. Used by the evidence PDF to list corroborating reports.
    """
    settings = get_settings()
    radius_km = radius_km if radius_km is not None else settings.CLUSTER_RADIUS_KM
    window = timedelta(
        hours=time_window_hours if time_window_hours is not None else settings.CLUSTER_TIME_WINDOW_HOURS
    )
    ref_time = reference_time or datetime.now(timezone.utc)

    def _time_diff(a: datetime, b: datetime) -> timedelta:
        # Make both tz-aware before subtracting
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return abs(a - b)

    return [
        p
        for p in incidents
        if _haversine_km(lat, lon, p.latitude, p.longitude) <= radius_km
        and _time_diff(p.reported_at, ref_time) <= window
    ]
