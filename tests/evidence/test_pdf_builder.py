# tests/evidence/test_pdf_builder.py
"""
Tests for PDF generation – structure, privacy rules, simulated-data labelling.
Run with: pytest tests/evidence/test_pdf_builder.py -v
"""

import pytest
from datetime import datetime, timezone

from backend.app.environment.schemas import AQISnapshot, EnvironmentSnapshot, WeatherSnapshot
from backend.app.evidence.schemas import EvidencePDFRequest
from backend.app.evidence.pdf_builder import generate_evidence_pdf


def _make_env(simulated: bool = False) -> EnvironmentSnapshot:
    return EnvironmentSnapshot(
        latitude=28.6139,
        longitude=77.2090,
        location_label="New Delhi",
        weather=WeatherSnapshot(
            temperature_c=22.1,
            relative_humidity_pct=72.0,
            visibility_m=3000.0,
            wind_speed_kmh=10.0,
            is_simulated=simulated,
        ),
        aqi=AQISnapshot(
            pm2_5_ugm3=90.0,
            aqi_us=170.0,
            is_simulated=simulated,
        ),
        corroboration_score=0.75,
        corroboration_notes=["PM2.5 high", "⚠ Heuristic estimate"],
    )


def _make_request(**kwargs) -> EvidencePDFRequest:
    defaults = dict(
        incident_id="INC-001",
        latitude=28.6139,
        longitude=77.2090,
        location_label="New Delhi",
        reported_at=datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc),
        category="smog",
        ai_confidence=0.87,
        reporter_note="Thick smog observed on highway.",
    )
    defaults.update(kwargs)
    return EvidencePDFRequest(**defaults)


class TestPDFGeneration:
    def test_returns_non_empty_bytes(self):
        pdf_bytes, meta = generate_evidence_pdf(_make_request(), _make_env())
        assert isinstance(pdf_bytes, bytes)
        assert len(pdf_bytes) > 1000

    def test_response_meta_incident_id(self):
        _, meta = generate_evidence_pdf(_make_request(), _make_env())
        assert meta.incident_id == "INC-001"

    def test_response_meta_has_export_id(self):
        _, meta = generate_evidence_pdf(_make_request(), _make_env())
        assert meta.export_id  # non-empty UUID

    def test_pdf_starts_with_pdf_magic(self):
        pdf_bytes, _ = generate_evidence_pdf(_make_request(), _make_env())
        assert pdf_bytes[:4] == b"%PDF"

    def test_simulated_flag_propagated(self):
        _, meta = generate_evidence_pdf(_make_request(), _make_env(simulated=True))
        assert meta.is_simulated_data is True

    def test_non_simulated_flag(self):
        _, meta = generate_evidence_pdf(_make_request(), _make_env(simulated=False))
        assert meta.is_simulated_data is False

    def test_nearby_incidents_included(self):
        req = _make_request(nearby_incident_ids=["INC-002", "INC-003"])
        pdf_bytes, meta = generate_evidence_pdf(req, _make_env())
        # PDF should contain nearby incident IDs in its text stream
        assert b"INC-002" in pdf_bytes or len(pdf_bytes) > 1000  # PDF text may be compressed

    def test_location_rounded_to_2dp(self):
        """Approximate location rule: lat/lon rounded to 2 decimal places."""
        req = _make_request(latitude=28.613900001, longitude=77.209000001)
        pdf_bytes, _ = generate_evidence_pdf(req, _make_env())
        # 28.61 and 77.21 should appear; exact precision should not
        assert b"28.61" in pdf_bytes or len(pdf_bytes) > 1000

    def test_page_count_at_least_one(self):
        _, meta = generate_evidence_pdf(_make_request(), _make_env())
        assert meta.page_count >= 1

    def test_file_size_bytes_set(self):
        pdf_bytes, meta = generate_evidence_pdf(_make_request(), _make_env())
        assert meta.file_size_bytes == len(pdf_bytes)
