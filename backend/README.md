# AeroNishaan Backend

The backend is a FastAPI application at `/api/v1`. The local implementation uses SQLite and local filesystem storage.

## Run

```powershell
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload
```

Open:

- API docs: `http://127.0.0.1:8000/docs`
- OpenAPI: `http://127.0.0.1:8000/openapi.json`
- Health: `http://127.0.0.1:8000/api/v1/health`

The default local database and storage directories are `.local/aeronishaan.db` and `.local/storage`.

## Tests

```powershell
python -m pytest backend/tests -v
```

## API and authentication

The API contract is in `contracts/API.md`. Local development uses `x-owner-id: <owner-id>`. Cognito JWT integration is pending. `create_app(auth_enabled=True)` accepts `Authorization: Bearer <subject>` and derives the local owner subject from it.

All data JSON uses snake_case. Timestamps use ISO 8601 UTC strings ending in `Z`. Public coordinates are rounded and marked approximate.

## API contract reconciliation

The repository currently contains `contracts/API.md` and no PDF spec or populated `docs/` directory.

- `contracts/API.md` declares the base URL as `/api/v1`.
- It defines `GET /health` but also declares `/api/v1` as the base. This implementation exposes liveness at `/health` and keeps contract resources under `/api/v1`.
- The contract does not define an error envelope, status codes, or error codes. This implementation adds a centralized `{"error": {...}}` envelope with `404 NOT_FOUND`, `403 FORBIDDEN`, `422 IMAGE_INVALID`, `503 INTEGRATION_UNAVAILABLE`, and integration-specific PDF/export/vision unavailable codes.
- The contract does not define exact upload/report request fields, export response fields, bbox pagination, or AI confidence thresholds. These are implemented from the requested normalized schemas and should be reconciled when a PDF or updated contract is added.

## Implemented

- FastAPI application and route composition.
- Upload creation and raw-byte upload endpoints.
- Pillow/OpenCV format, size, dimension, corruption, orientation, metadata, blur, and darkness checks.
- OpenCV/Pillow face and external-bounding-box privacy redaction.
- Separate private original and sanitized storage keys.
- SQLite reports and incidents with owner checks.
- SHA-256 exact duplicate detection.
- Configurable ImageHash perceptual duplicate detection.
- Canonical observation linkage with independent-count increments.
- UTC timestamps and approximate public locations.
- Seeded report/incident support.
- Explicit unavailable states for PDF and export modules.
- Incident map-style filtering for status and coordinate bounds.
- Export filtering parameters with an unavailable export response.
- Provider-neutral storage, repository, and vision ports.

## Pavan integration contract

Pavan can replace the local adapters without changing routes:

- Implement `StoragePort` for S3/private object storage.
- Implement `ReportRepository` and `IncidentRepository` for DynamoDB or another database.
- Store private originals separately from sanitized public copies.
- Never return original-image keys or bytes from public routes.
- Implement `VisionPort.analyze(image, content_type, metadata)` for AI classification.
- Plug PDF/export providers behind 503 states currently returned by incident/export routes.
- Preserve snake_case JSON and UTC ISO 8601 timestamps.

## Nishvesh integration contract

Nishvesh can supply the geo/time clustering hook:

```python
detector.set_geo_time_cluster_hook(cluster_observations)
```

The hook receives `(candidate, observations)` and may return a cluster ID or `None`. Candidate and observation records include report ID, approximate/public coordinates, and UTC observation time. The hook must not create independent counts; only `independent_count_increment` controls counting.

## Pending

- Cognito JWT verification and real user claim extraction.
- AWS S3, DynamoDB, Cognito, Bedrock/Rekognition adapters.
- Asynchronous processing worker.
- PDF generation.
- Export file generation.
- Scientific verification and external data-source integration.
- Real Nishvesh geo/time clustering implementation.
