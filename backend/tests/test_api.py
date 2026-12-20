from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from backend.app.main import create_app
from backend.app.ports.repositories import Report, ReportStatus
from backend.app.services.duplicate_detection import DuplicateDetectionService
from backend.app.services.image_validation import ImageValidationService
from backend.app.services.privacy import PrivacyService
from backend.app.services.processing import ProcessingService
from backend.app.adapters.sqlite_repository import SQLiteReportRepository


def jpeg_bytes(color=(180, 180, 180), size=(640, 480)):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_health(api):
    response = await api.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["timestamp"].endswith("Z")
    assert (await api.get("/health")).status_code == 404


@pytest.mark.asyncio
async def test_upload_validation_and_report_state(api, owner_headers):
    created = await api.post("/api/v1/uploads", headers=owner_headers, json={"content_type": "image/jpeg"})
    assert created.status_code == 201
    upload_id = created.json()["id"]

    uploaded = await api.put(
        f"/api/v1/uploads/{upload_id}/content",
        headers={**owner_headers, "content-type": "image/jpeg"},
        content=jpeg_bytes(),
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["raw_exposed"] is False
    assert "/original" not in uploaded.json()["key"]

    report = await api.post(
        "/api/v1/reports",
        headers=owner_headers,
        json={"upload_id": upload_id, "latitude": 17.385044, "longitude": 78.486671},
    )
    assert report.status_code == 202
    data = report.json()
    assert data["status"] == "queued"
    assert data["public_location"]["approximate"] is True
    assert "private_storage_ref" not in data
    assert "exact_sha256" not in data

    fetched = await api.get(f"/api/v1/reports/{data['id']}", headers=owner_headers)
    assert fetched.status_code == 200
    assert "private_storage_ref" not in fetched.json()

    deleted = await api.delete(f"/api/v1/reports/{data['id']}", headers=owner_headers)
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_corrupted_oversized_and_path_traversal_rejected(api, owner_headers):
    created = await api.post("/api/v1/uploads", headers=owner_headers)
    upload_id = created.json()["id"]

    corrupted = await api.put(
        f"/api/v1/uploads/{upload_id}/content",
        headers=owner_headers,
        content=b"\xff\xd8\xffcorrupt\xff\xd9",
    )
    assert corrupted.status_code == 422

    oversized = await api.put(
        f"/api/v1/uploads/{upload_id}/content",
        headers=owner_headers,
        content=b"\xff\xd8\xff" + (b"x" * (10 * 1024 * 1024)) + b"\xff\xd9",
    )
    assert oversized.status_code == 422

    traversal = await api.put(
        "/api/v1/uploads/..%2Foutside/content",
        headers=owner_headers,
        content=jpeg_bytes(),
    )
    assert traversal.status_code in (400, 404)


@pytest.mark.asyncio
async def test_invalid_report_upload_id_and_owner_isolation(api, owner_headers):
    invalid = await api.post(
        "/api/v1/reports",
        headers=owner_headers,
        json={"upload_id": "upload-1"},
    )
    assert invalid.status_code == 400

    created = await api.post(
        "/api/v1/reports",
        headers=owner_headers,
        json={"upload_id": str(uuid4())},
    )
    report_id = created.json()["id"]
    forbidden = await api.get(
        f"/api/v1/reports/{report_id}",
        headers={"x-owner-id": "owner-b"},
    )
    assert forbidden.status_code == 403

    missing_auth = await api.get("/api/v1/reports/report-1")
    assert missing_auth.status_code == 401


@pytest.mark.asyncio
async def test_privacy_and_unavailable_ai_states(api, owner_headers):
    result = PrivacyService().sanitize(
        jpeg_bytes(),
        external_boxes=[
            {"kind": "plate", "left": 100, "top": 100, "width": 200, "height": 80, "confidence": 0.99},
            {"kind": "face", "left": 0.2, "top": 0.2, "width": 0.2, "height": 0.2, "confidence": 0.5},
        ],
    )
    assert result.sanitized_bytes != jpeg_bytes()
    assert result.needs_review

    environment = await api.get("/api/v1/environment")
    assert environment.status_code == 200
    assert environment.json()["vision"] == "unavailable"
    assert environment.json()["aws"] == "unavailable"

    pdf = await api.post("/api/v1/incidents/unknown/pdf", headers=owner_headers)
    assert pdf.status_code == 404


@pytest.mark.asyncio
async def test_duplicates_and_state_transitions(tmp_path):
    detector = DuplicateDetectionService(tmp_path / "duplicates.db")
    image = jpeg_bytes()
    first = detector.detect("observation-1", "report-1", image)
    second = detector.detect("observation-2", "report-2", image)
    assert first.independent_count_increment == 1
    assert second.is_duplicate is True
    assert second.independent_count_increment == 0
    detector.close()

    report = Report(id="report-1", owner_id="owner-a")
    assert report.status == ReportStatus.UPLOADED


@pytest.mark.asyncio
async def test_processing_state_moves_to_review_when_ai_unavailable(tmp_path):
    repository = SQLiteReportRepository(tmp_path / "states.db")
    report = Report(
        id="report-state",
        owner_id="owner-a",
        status=ReportStatus.QUEUE,
    )
    repository.create(report)

    processed = ProcessingService(repository, vision=None).process(
        report,
        owner_id="owner-a",
    )

    assert report.status == ReportStatus.REVIEW
    assert processed.status == ReportStatus.REVIEW
    assert processed.to_dict()["status"] == "review"
    repository.close()


@pytest.mark.asyncio
async def test_auth_mode_and_map_export_filters(tmp_path):
    app = create_app(
        database=tmp_path / "auth.db",
        storage_root=tmp_path / "auth-uploads",
        auth_enabled=True,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        unauthenticated = await client.get("/api/v1/reports/report-1")
        assert unauthenticated.status_code == 401

        incidents = await client.get(
            "/api/v1/incidents",
            headers={
                "authorization": "Bearer owner-a",
                "x-owner-id": "owner-a",
            },
            params={
                "status": "review",
                "min_latitude": 10,
                "max_latitude": 20,
                "min_longitude": 70,
                "max_longitude": 80,
            },
        )
        assert incidents.status_code == 200
        assert incidents.json() == []

        exported = await client.get(
            "/api/v1/exports/export-1",
            headers={
                "authorization": "Bearer owner-a",
                "x-owner-id": "owner-a",
            },
            params={
                "status": "accepted",
                "category": "smog",
                "min_latitude": 10,
                "max_latitude": 20,
            },
        )
        assert exported.status_code == 503
        assert exported.json()["error"]["code"] == "EXPORT_UNAVAILABLE"
        assert exported.json()["error"]["details"]["detail"]["filters"]["category"] == "smog"

    app.state.report_repository.close()
    app.state.incident_repository.close()
    app.state.duplicate_detection.close()
