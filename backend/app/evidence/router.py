# backend/app/evidence/router.py
# Serves:
#   POST /api/v1/incidents/{id}/pdf
#   GET  /api/v1/exports/{id}
#
# Mukunda mounts both routers in backend/app/main.py (see integration notes).

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
import io

from ..core.config import get_settings
from ..environment.weather import fetch_environment
from .pdf_builder import generate_evidence_pdf
from .schemas import EvidencePDFRequest, EvidencePDFResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["evidence"])


@router.post(
    "/api/v1/incidents/{incident_id}/pdf",
    response_model=EvidencePDFResponse,
    summary="Generate downloadable evidence PDF for an incident",
    description=(
        "Fetches live weather + AQI for the incident's coordinates, scores "
        "environmental corroboration, and builds a PDF containing: "
        "incident summary, approximate map, privacy-safe photo (if provided), "
        "weather table, AQI table, corroboration score, and nearby incidents. "
        "Simulated/estimated data is clearly labelled. "
        "The PDF bytes are written to disk; the presigned S3 URL is added "
        "by Preethi's AWS module after upload."
    ),
)
async def create_evidence_pdf(
    incident_id: str,
    body: EvidencePDFRequest,
) -> EvidencePDFResponse:
    if body.incident_id != incident_id:
        raise HTTPException(
            status_code=422,
            detail="incident_id in path and body must match",
        )

    # 1. Fetch live environment data
    env = await fetch_environment(
        lat=body.latitude,
        lon=body.longitude,
        label=body.location_label,
    )

    # 2. Build PDF
    try:
        _pdf_bytes, response = generate_evidence_pdf(request=body, env=env)
    except Exception as exc:
        logger.exception("PDF generation failed for incident %s", incident_id)
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {exc}")

    # 3. pdf_url will be populated by Preethi's S3 upload hook:
    #    response.pdf_url = await s3_client.upload_evidence_pdf(export_id, _pdf_bytes)
    return response


@router.get(
    "/api/v1/exports/{export_id}",
    summary="Download a generated evidence PDF",
    description=(
        "Streams the evidence PDF identified by export_id. "
        "If Preethi's S3 module is active, redirect to the presigned URL instead."
    ),
    responses={
        200: {"content": {"application/pdf": {}}, "description": "PDF file"},
        404: {"description": "Export not found"},
    },
)
async def download_evidence_pdf(export_id: str):
    settings = get_settings()
    # Sanitise: no path traversal
    safe_id = export_id.replace("/", "").replace("..", "")
    path = os.path.join(settings.PDF_OUTPUT_DIR, f"{safe_id}.pdf")

    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Export not found")

    return FileResponse(
        path=path,
        media_type="application/pdf",
        filename=f"AeroNishaan_Evidence_{safe_id}.pdf",
    )
