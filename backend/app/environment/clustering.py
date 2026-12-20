from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple


# ──────────────────────────────────────────────────────────────────────
# Category compatibility – must be defined before cluster_incidents uses it
# ──────────────────────────────────────────────────────────────────────

# Category compatibility matrix.
# Reports with compatible categories can be clustered together.
# Incompatible categories are always rejected.
_COMPATIBLE_CATEGORIES: Dict[str, set[str]] = {
    "fog": {"fog", "unclear", "haze"},
    "smog": {"smog", "haze", "unclear"},
    "smoke": {"smoke", "unclear", "fog"},
    "dust": {"dust", "unclear", "haze"},
    "unclear": {"fog", "smog", "smoke", "dust", "haze", "unclear"},
    "irrelevant": set(),  # never compatible with anything
}


def _category_compatible(cat_a: str, cat_b: str) -> bool:
    """Check if two categories are compatible for clustering."""
    if cat_a not in _COMPATIBLE_CATEGORIES or cat_b not in _COMPATIBLE_CATEGORIES:
        return False
    return cat_b in _COMPATIBLE_CATEGORIES[cat_a]


# ──────────────────────────────────────────────────────────────────────
# Cluster result type – used by cluster_incidents (backward compat)
# ──────────────────────────────────────────────────────────────────────

class Cluster:
    """Result of an incident cluster, backward-compatible with existing tests.

    Attributes:
        count: Number of incidents in this cluster.
        incidents: List of IncidentPoint objects.
        dominant_category: The most frequent category in the cluster.
    """

    __slots__ = ("count", "incidents", "dominant_category")

    def __init__(self, count: int, incidents: List[IncidentPoint], dominant_category: str):
        self.count = count
        self.incidents = incidents
        self.dominant_category = dominant_category


class IncidentPoint:
    """Incident point for clustering.

    Attributes:
        incident_id: Unique identifier for the incident.
        latitude: Latitude in decimal degrees.
        longitude: Longitude in decimal degrees.
        reported_at: ISO 8601 UTC timestamp.
        category: Incident category.
    """

    def __init__(
        self,
        incident_id: str,
        latitude: float,
        longitude: float,
        reported_at: datetime,
        category: str,
    ):
        self.incident_id = incident_id
        self.latitude = latitude
        self.longitude = longitude
        self.reported_at = reported_at
        self.category = category


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────

def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute Haversine distance between two points in kilometres."""
    R = 6371.0  # Earth radius in km

    lat1_r, lon1_r = math.radians(lat1), math.radians(lon1)
    lat2_r, lon2_r = math.radians(lat2), math.radians(lon2)

    dlat = lat2_r - lat1_r
    dlon = lon2_r - lon1_r

    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))

    return R * c


def _safe_get(obj: Any, key: str, default: Any = None) -> Any:
    """Safely get an attribute or dict key."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    for k in (key,):
        if hasattr(obj, k):
            return getattr(obj, k)
    return default


def _extract_id(c: Any) -> str:
    return str(_safe_get(c, "incident_id", _safe_get(c, "id", "unknown")))


def _extract_lat(c: Any) -> float:
    return float(_safe_get(c, "latitude", 0.0))


def _extract_lon(c: Any) -> float:
    return float(_safe_get(c, "longitude", 0.0))


def _extract_rpt(c: Any) -> Any:
    return _safe_get(c, "reported_at", None)


def _extract_cat(c: Any) -> str:
    return str(_safe_get(c, "category", "unclear"))


def _fmt_none(val: Any) -> str:
    return "N/A" if val is None else f"{val:.1f}"


def _build_cluster(incidents: List[IncidentPoint]) -> Cluster:
    if not incidents:
        return Cluster(count=0, incidents=[], dominant_category="")
    return Cluster(
        count=len(incidents),
        incidents=incidents,
        dominant_category=max(
            (inc.category for inc in incidents),
            key=lambda c: sum(1 for i in incidents if i.category == c),
        ),
    )


# ──────────────────────────────────────────────────────────────────────
# cluster_report (new interface per prompt spec s.6.D)
# ──────────────────────────────────────────────────────────────────────

def cluster_report(
    report: Dict[str, Any],
    candidates: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Determine whether a new report should be linked to an existing incident.

    Public interface per prompt s.6.D:
        cluster_report(report, candidates)

    Returns dict with keys: decision, linked_incident_id, link_reason,
    distance_km, time_diff_hours, support_level, independent_report_count,
    seeded, ambiguous_note.
    """
    report_lat = _extract_lat(report)
    report_lon = _extract_lon(report)
    reported_at = report.get("reported_at")
    report_category = _extract_cat(report)
    if report_category not in ["fog", "smog", "smoke", "dust", "unclear", "irrelevant"]:
        report_category = "unclear"

    if isinstance(reported_at, str):
        try:
            reported_at = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            reported_at = datetime.now(timezone.utc)

    # Rule 1: Reject incompatible categories
    compatible_candidates: List[Dict[str, Any]] = []
    for c in candidates:
        c_cat = _extract_cat(c)
        if _category_compatible(report_category, c_cat):
            compatible_candidates.append(c)

    # Rule 2: Filter by distance (<=500m) and time (<=2h)
    eligible_candidates: List[Dict[str, Any]] = []
    for c in compatible_candidates:
        c_lat = _extract_lat(c)
        c_lon = _extract_lon(c)
        c_at = _extract_rpt(c)

        dist_km = _haversine_km(report_lat, report_lon, c_lat, c_lon)
        dist_m = dist_km * 1000.0

        if isinstance(c_at, datetime):
            time_diff_h = abs(reported_at - c_at).total_seconds() / 3600.0
        else:
            try:
                if isinstance(c_at, str):
                    c_at = datetime.fromisoformat(c_at.replace("Z", "+00:00"))
                time_diff_h = abs(reported_at - c_at).total_seconds() / 3600.0
            except (ValueError, AttributeError):
                time_diff_h = float("inf")

        if dist_m <= 500.0 and time_diff_h <= 2.0:
            eligible_candidates.append(c)

    # Rule 3: No eligible → separate (or duplicate)
    if not eligible_candidates:
        is_dup = False
        rs = report.get("sha256")
        if rs:
            for c in compatible_candidates:
                if _safe_get(c, "sha256") == rs:
                    is_dup = True
                    break
        if is_dup:
            return {
                "decision": "duplicate",
                "linked_incident_id": None,
                "link_reason": "Duplicate SHA-256 flag – linked to existing incident",
                "distance_km": None,
                "time_diff_hours": None,
                "support_level": "none",
                "independent_report_count": 0,
                "seeded": bool(report.get("seeded", False)),
            }
        return {
            "decision": "separate",
            "linked_incident_id": None,
            "link_reason": "No nearby compatible reports within 500 m / 2 hours",
            "distance_km": None,
            "time_diff_hours": None,
            "support_level": "none",
            "independent_report_count": 0,
            "seeded": bool(report.get("seeded", False)),
        }

    # Rule 4: Exactly one eligible → link
    if len(eligible_candidates) == 1:
        c = eligible_candidates[0]
        c_id = _extract_id(c)
        c_at = _extract_rpt(c)
        c_dist_m = _haversine_km(report_lat, report_lon, _extract_lat(c), _extract_lon(c)) * 1000.0

        c_time_h = None
        if isinstance(c_at, datetime) and isinstance(reported_at, datetime):
            c_time_h = abs(reported_at - c_at).total_seconds() / 3600.0

        c_time_str = f"{c_time_h:.1f}" if c_time_h is not None else "N/A"
        return {
            "decision": "link",
            "linked_incident_id": c_id,
            "link_reason": (
                f"Compatible category, {c_dist_m:.0f} m distance, "
                f"{c_time_str} h time difference"
            ),
            "distance_km": c_dist_m / 1000.0,
            "time_diff_hours": c_time_h,
            "support_level": _support_level_from_score(
                len(compatible_candidates), len(eligible_candidates)
            ),
            "independent_report_count": _independent_count(
                report, compatible_candidates, eligible_candidates
            ),
            "seeded": bool(report.get("seeded", False)),
        }

    # Rule 5: Multiple eligible → link to nearest (ambiguous)
    def _sort_key(c: Any) -> Tuple[float, Optional[float]]:
        d = _haversine_km(report_lat, report_lon, _extract_lat(c), _extract_lon(c)) * 1000.0
        c_at = _extract_rpt(c)
        t = None
        if isinstance(c_at, datetime) and isinstance(reported_at, datetime):
            t = abs(reported_at - c_at).total_seconds() / 3600.0
        return (d, t)

    elig_sorted = sorted(eligible_candidates, key=_sort_key)
    nearest = elig_sorted[0]
    c_id = _extract_id(nearest)
    c_dist_m = _haversine_km(report_lat, report_lon, _extract_lat(nearest), _extract_lon(nearest)) * 1000.0
    c_time_h = None
    c_at = _extract_rpt(nearest)
    if isinstance(c_at, datetime) and isinstance(reported_at, datetime):
        c_time_h = abs(reported_at - c_at).total_seconds() / 3600.0
    c_time_str = f"{c_time_h:.1f}" if c_time_h is not None else "N/A"

    return {
        "decision": "link",
        "linked_incident_id": c_id,
        "link_reason": (
            f"Multiple compatible reports found; linking to nearest: "
            f"{c_dist_m:.0f} m distance, "
            f"{c_time_str} h time difference. "
            f"Ambiguous case – review before finalizing."
        ),
        "distance_km": c_dist_m / 1000.0,
        "time_diff_hours": c_time_h,
        "support_level": _support_level_from_score(
            len(compatible_candidates), len(eligible_candidates)
        ),
        "independent_report_count": _independent_count(
            report, compatible_candidates, eligible_candidates
        ),
        "seeded": bool(report.get("seeded", False)),
        "ambiguous_note": f"{len(eligible_candidates)} eligible candidates found; review recommended",
    }


def _support_level_from_score(
    compatible_count: int, eligible_count: int
) -> str:
    if eligible_count == 0:
        return "none"
    if eligible_count == 1:
        if compatible_count >= 3:
            return "high"
        if compatible_count >= 1:
            return "moderate"
        return "low"
    if eligible_count <= 3:
        if compatible_count >= 5:
            return "high"
        if compatible_count >= 2:
            return "moderate"
        return "low"
    if compatible_count >= 8:
        return "high"
    if compatible_count >= 3:
        return "moderate"
    return "low"


def _independent_count(
    report: Dict[str, Any],
    compatible_candidates: List[Dict[str, Any]],
    eligible_candidates: List[Dict[str, Any]],
) -> int:
    count = 0
    rs = report.get("sha256")
    seen: set[str] = set()
    if rs:
        seen.add(rs)
    for c in eligible_candidates:
        cs = _safe_get(c, "sha256")
        if cs in seen:
            continue
        seen.add(cs)
        count += 1
    return count


# ──────────────────────────────────────────────────────────────────────
# cluster_incidents (backward compatible with existing tests)
# ──────────────────────────────────────────────────────────────────────

def cluster_incidents(
    pts: List[Any],
    radius_km: float = 5.0,
    time_window_hours: float = 6.0,
) -> List[Cluster]:
    if not pts:
        return []

    # Normalize to IncidentPoint
    ipoints: List[IncidentPoint] = []
    for p in pts:
        if isinstance(p, IncidentPoint):
            ipoints.append(p)
        else:
            lat = float(_safe_get(p, "latitude", 0.0))
            lon = float(_safe_get(p, "longitude", 0.0))
            cat = _safe_get(p, "category", "unclear")
            rat = _safe_get(p, "reported_at", datetime.now(timezone.utc))
            if isinstance(rat, str):
                try:
                    rat = datetime.fromisoformat(rat.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    rat = datetime.now(timezone.utc)
            iid = _safe_get(p, "incident_id", _safe_get(p, "id", "point"))
            ipoints.append(IncidentPoint(incident_id=iid, latitude=lat, longitude=lon, reported_at=rat, category=cat))

    # Group by compatible categories and distance/time
    clusters: List[Cluster] = []
    used: set[int] = set()

    for i in range(len(ipoints)):
        if i in used:
            continue
        group = [ipoints[i]]
        used.add(i)
        for j in range(i + 1, len(ipoints)):
            if j in used:
                continue
            p2 = ipoints[j]
            if not _category_compatible(ipoints[i].category, p2.category):
                continue
            d = _haversine_km(ipoints[i].latitude, ipoints[i].longitude, p2.latitude, p2.longitude)
            if d > radius_km:
                continue
            t1, t2 = ipoints[i].reported_at, p2.reported_at
            td = abs((t1 - t2).total_seconds() / 3600.0) if isinstance(t1, datetime) and isinstance(t2, datetime) else float("inf")
            if td > time_window_hours:
                continue
            group.append(p2)
            used.add(j)
        clusters.append(_build_cluster(group))
    return clusters


# ──────────────────────────────────────────────────────────────────────
# find_nearby_incidents (backward compatible)
# ──────────────────────────────────────────────────────────────────────

def find_nearby_incidents(
    ref_lat: float,
    ref_lon: float,
    candidates: List[Dict[str, Any]],
    radius_km: float = 5.0,
    time_window_hours: float = 6.0,
    reference_time: datetime | None = None,
) -> List[IncidentPoint]:
    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    nearby: List[IncidentPoint] = []
    for c in candidates:
        clat = float(_safe_get(c, "latitude", 0.0))
        clon = float(_safe_get(c, "longitude", 0.0))
        cat = _safe_get(c, "category", "unclear")
        rat = _safe_get(c, "reported_at", None)
        if isinstance(rat, str):
            try:
                rat = datetime.fromisoformat(rat.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                rat = datetime.now(timezone.utc)

        d = _haversine_km(ref_lat, ref_lon, clat, clon) if clat and clon and ref_lat and ref_lon else float("inf")
        if not (d <= radius_km):
            continue

        if isinstance(rat, datetime):
            td = abs((rat - reference_time).total_seconds() / 3600.0)
        else:
            try:
                if isinstance(rat, str):
                    rat = datetime.fromisoformat(rat.replace("Z", "+00:00"))
                td = abs((rat - reference_time).total_seconds() / 3600.0)
            except (ValueError, AttributeError):
                td = float("inf")

        if td <= time_window_hours:
            nearby.append(
                IncidentPoint(
                    incident_id=_safe_get(c, "incident_id", _safe_get(c, "id", "unknown")),
                    latitude=clat,
                    longitude=clon,
                    reported_at=rat,
                    category=cat,
                )
            )
    return nearby
