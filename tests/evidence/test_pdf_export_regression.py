"""Focused PDF download regressions; no AWS calls or credentials required."""
import asyncio
import hashlib
import io
import json
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from fastapi import HTTPException

from backend.app.api.routes import incidents
from backend.app.ports.repositories import ForbiddenError


def _export(image_key="uploads/sample/sanitized", uncertain_count=0):
    stream = io.BytesIO()
    Image.new("RGB", (320, 200), "white").save(stream, format="JPEG")
    image = stream.getvalue()
    owner = "test-owner"
    location = SimpleNamespace(latitude=22.29, longitude=73.36)
    incident = SimpleNamespace(id="sample-incident", report_id="sample-report",
                               public_location=location, to_dict=lambda: {})
    report = SimpleNamespace(id=incident.report_id, category=SimpleNamespace(value="smoke"),
                             observed_at=datetime.now(timezone.utc)-timedelta(days=2),
                             privacy_status="review", status="review", seeded=False,
                             image_key=image_key, exact_sha256="a"*64)
    analysis = {"provider": "gemini", "model": "test-model", "summary": "Sample summary",
                "status": "completed", "confidence": 0.7, "simulated": False}
    records = {
        "reports/sample-report/processing": json.dumps({
            "privacy": {"uncertain_count": uncertain_count, "masked_count": 3},
            "duplicate": {"status": "detected", "is_duplicate": False},
        }).encode(),
        "analysis/sample-report.json": json.dumps(analysis).encode(),
        "uploads/sample/sanitized": image,
    }
    storage = Mock()
    storage.get.side_effect = lambda _owner, key: records[key]
    service = Mock()
    service.get_incident.return_value = incident
    service.get_report.return_value = report
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(storage=storage)))
    with patch.object(incidents, "owner_id", return_value=owner), \
         patch.object(incidents, "report_service", return_value=service), \
         patch.object(incidents, "generate_evidence_pdf", wraps=incidents.generate_evidence_pdf) as builder:
        result = asyncio.run(incidents.incident_pdf(incident.id, request))
        body, env = builder.call_args.args
    assert result.body.startswith(b"%PDF")
    assert result.headers["cache-control"] == "no-store"
    assert storage.put.call_count == 2
    assert body.corroboration_available is False
    assert env.weather.source == "Unavailable"
    assert body.ai_provider == "gemini" and body.ai_model == "test-model"
    assert body.ai_summary == "Sample summary"
    assert "No duplicate match" in body.duplicate_summary
    assert "3 masked regions" in body.privacy_summary
    assert body.submitted_sha256 == "a"*64
    keys = [call.args[1] for call in storage.get.call_args_list]
    return body, keys, hashlib.sha256(image).hexdigest()


def test_pdf_uses_stored_analysis_and_sanitized_bytes():
    body, keys, digest = _export()
    assert body.image_sha256 == digest
    assert body.image_b64
    assert "uploads/sample/sanitized" in keys
    assert "uploads/sample/original" not in keys


def test_pdf_never_reads_original():
    body, keys, _ = _export(image_key="uploads/sample/original")
    assert body.image_b64 is None
    assert "uploads/sample/original" not in keys


def test_pdf_excludes_explicitly_uncertain_candidate():
    body, keys, _ = _export(uncertain_count=1)
    assert body.image_b64 is None
    assert "uploads/sample/sanitized" not in keys


def test_pdf_preserves_owner_authorization():
    service = Mock()
    service.get_incident.side_effect = ForbiddenError("Access denied")
    with patch.object(incidents, "owner_id", return_value="other-owner"), \
         patch.object(incidents, "report_service", return_value=service):
        try:
            asyncio.run(incidents.incident_pdf("sample-incident", Mock()))
        except HTTPException as exc:
            assert exc.status_code == 403
        else:
            raise AssertionError("Expected HTTP 403")
    service.get_report.assert_not_called()
