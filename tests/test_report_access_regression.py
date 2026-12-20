"""Owner-scoped report actions and exact duplicate regressions, no cloud required."""
import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from fastapi import HTTPException, Response
from backend.app.adapters.local_storage import LocalStorageAdapter
from backend.app.adapters.sqlite_repository import SQLiteIncidentRepository, SQLiteReportRepository
from backend.app.api.routes import reports, incidents
from backend.app.ports.repositories import ReportStatus, ReportCategory

OWNER = "test-owner"
OTHER = "another-owner"


def fixture(root):
    store = LocalStorageAdapter(root / "storage")
    reports_repo = SQLiteReportRepository(root / "db.sqlite")
    incidents_repo = SQLiteIncidentRepository(root / "db.sqlite")
    detector = Mock()
    detector.detect.return_value = SimpleNamespace(to_dict=lambda: {"is_duplicate": False})
    state = SimpleNamespace(storage=store, report_repository=reports_repo,
                            incident_repository=incidents_repo, aws_enabled=False,
                            duplicate_detection=detector, vision=None, auth_enabled=False)
    return state


def request(state, owner=OWNER):
    return SimpleNamespace(app=SimpleNamespace(state=state), headers={"x-owner-id": owner})


def submit(state, data, owner=OWNER):
    upload = str(uuid4())
    for suffix, content in (("original", data), ("sanitized", data),
                            ("quality", b"good"), ("processing", b"{}")):
        state.storage.put(owner, f"uploads/{upload}/{suffix}", content, "application/octet-stream")
    response = asyncio.run(reports.create_report(
        reports.ReportCreateRequest(upload_id=upload, latitude=22.3, longitude=73.18),
        request(state, owner)))
    return response, upload


def test_exact_duplicate_preserves_one_report_and_one_incident():
    with tempfile.TemporaryDirectory() as tmp:
        state = fixture(Path(tmp))
        first, _ = submit(state, b"photo")
        second, _ = submit(state, b"photo")
        assert second["id"] == first["id"]
        assert second["incident_id"] == first["incident_id"]
        assert second["duplicate_submission"] is True
        assert len(state.report_repository.list_for_owner(OWNER)) == 1
        assert len(state.incident_repository.list_for_owner(OWNER)) == 1
        assert state.duplicate_detection.detect.call_count == 1
        assert state.report_repository.get(first["id"], OWNER).exact_sha256
        distinct, _ = submit(state, b"different photo")
        assert distinct["id"] != first["id"]
        assert len(state.incident_repository.list_for_owner(OWNER)) == 2


def test_legacy_hash_and_owner_isolation():
    with tempfile.TemporaryDirectory() as tmp:
        state = fixture(Path(tmp))
        first, _ = submit(state, b"photo")
        old = state.report_repository.get(first["id"], OWNER)
        old.exact_sha256 = None
        state.report_repository.update(old, OWNER)
        duplicate, _ = submit(state, b"photo")
        assert duplicate["id"] == first["id"]
        other, _ = submit(state, b"photo", OTHER)
        assert other["id"] != first["id"]
        assert not other.get("duplicate_submission", False)


def test_report_list_loads_real_analysis():
    with tempfile.TemporaryDirectory() as tmp:
        state = fixture(Path(tmp))
        first, _ = submit(state, b"photo")
        dbrow = state.report_repository.get(first["id"], OWNER)
        dbrow.category = ReportCategory.SMOG
        dbrow.status = ReportStatus.REVIEW
        state.report_repository.update(dbrow, OWNER)
        analysis = {"category": "smog", "provider": "gemini", "status": "completed"}
        state.storage.put(OWNER, f"analysis/{first['id']}.json", json.dumps(analysis).encode(), "application/json")
        rows = asyncio.run(reports.list_reports(request(state)))
        assert rows[0]["analysis"] == analysis
        assert "exact_sha256" not in rows[0]
        assert asyncio.run(reports.list_reports(request(state, OTHER))) == []


def test_pdf_resolves_legacy_incident_and_does_not_cross_owners():
    with tempfile.TemporaryDirectory() as tmp:
        state = fixture(Path(tmp))
        first, _ = submit(state, b"photo")
        dbrow = state.report_repository.get(first["id"], OWNER)
        dbrow.incident_id = None
        state.report_repository.update(dbrow, OWNER)
        with patch.object(incidents, "incident_pdf", new_callable=AsyncMock) as renderer:
            renderer.return_value = Response(b"%PDF-test", media_type="application/pdf")
            response = asyncio.run(reports.report_pdf(first["id"], request(state)))
            assert response.body.startswith(b"%PDF")
            assert renderer.call_args.args[0] == first["incident_id"]
            try:
                asyncio.run(reports.report_pdf(first["id"], request(state, OTHER)))
            except HTTPException as exc:
                assert exc.status_code == 403
            else:
                raise AssertionError("Expected owner authorization")
            assert renderer.call_count == 1
        state.incident_repository.delete(first["incident_id"], OWNER)
        try:
            asyncio.run(reports.report_pdf(first["id"], request(state)))
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("Expected explicit no-incident message")
