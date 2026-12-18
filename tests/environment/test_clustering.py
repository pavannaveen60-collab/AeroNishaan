# tests/environment/test_clustering.py
"""
Tests for incident clustering and nearby-incident lookup.
Run with: pytest tests/environment/test_clustering.py -v
"""

import pytest
from datetime import datetime, timezone, timedelta
from backend.app.environment.clustering import (
    IncidentPoint,
    cluster_incidents,
    find_nearby_incidents,
)


def _point(iid: str, lat: float, lon: float, hours_offset: int = 0, cat: str = "smog") -> IncidentPoint:
    ts = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc) + timedelta(hours=hours_offset)
    return IncidentPoint(incident_id=iid, latitude=lat, longitude=lon, reported_at=ts, category=cat)


class TestClustering:
    def test_single_incident_forms_own_cluster(self):
        pts = [_point("A", 28.6, 77.2)]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        assert len(clusters) == 1
        assert clusters[0].count == 1

    def test_two_close_incidents_merge(self):
        # ~0.3 km apart, same time
        pts = [
            _point("A", 28.600, 77.200),
            _point("B", 28.603, 77.203),
        ]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        assert len(clusters) == 1
        assert clusters[0].count == 2

    def test_distant_incidents_do_not_merge(self):
        # ~100 km apart
        pts = [
            _point("A", 28.6, 77.2),
            _point("B", 29.5, 77.2),
        ]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        assert len(clusters) == 2

    def test_time_separated_incidents_do_not_merge(self):
        pts = [
            _point("A", 28.600, 77.200, hours_offset=0),
            _point("B", 28.603, 77.203, hours_offset=10),  # > 6h window
        ]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        assert len(clusters) == 2

    def test_dominant_category(self):
        pts = [
            _point("A", 28.600, 77.200, cat="smog"),
            _point("B", 28.601, 77.201, cat="smog"),
            _point("C", 28.602, 77.202, cat="fog"),
        ]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        assert clusters[0].dominant_category == "smog"

    def test_empty_input(self):
        assert cluster_incidents([]) == []

    def test_no_duplicate_assignments(self):
        pts = [_point(str(i), 28.6 + i * 0.001, 77.2) for i in range(10)]
        clusters = cluster_incidents(pts, radius_km=5, time_window_hours=6)
        all_ids = [iid for c in clusters for iid in [p.incident_id for p in c.incidents]]
        assert len(all_ids) == len(set(all_ids))


class TestNearbyIncidents:
    def test_finds_nearby(self):
        ref = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        pts = [
            _point("A", 28.600, 77.200),
            _point("B", 28.603, 77.203),
            _point("FAR", 29.5, 77.2),
        ]
        nearby = find_nearby_incidents(
            28.600, 77.200, pts, radius_km=5, time_window_hours=6, reference_time=ref
        )
        ids = [p.incident_id for p in nearby]
        assert "A" in ids
        assert "B" in ids
        assert "FAR" not in ids

    def test_time_filter(self):
        ref = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        pts = [
            _point("IN", 28.600, 77.200, hours_offset=0),
            _point("OUT", 28.600, 77.200, hours_offset=10),
        ]
        nearby = find_nearby_incidents(
            28.600, 77.200, pts,
            radius_km=5, time_window_hours=6,
            reference_time=ref,
        )
        ids = [p.incident_id for p in nearby]
        assert "IN" in ids
        assert "OUT" not in ids
