# backend/app/evidence/schemas.py
# Request / response models for POST /api/v1/incidents/{id}/pdf
# and GET /api/v1/exports/{id}

from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class EvidencePDFRequest(BaseModel):
    """
    Body for POST /api/v1/incidents/{id}/pdf
    Sent by the frontend or Mukunda's incident pipeline.
    """

    incident_id: str
    latitude: float
    longitude: float
    location_label: str = "Unknown"
    reported_at: datetime
    category: str
    # Optional base64-encoded image (privacy-safe: faces/plates already blurred
    # by Mukunda's image processing pipeline before reaching here)
    image_b64: Optional[str] = Field(
        None,
        description=(
            "Privacy-safe image, base64-encoded. "
            "Faces and vehicle plates must be blurred before submission."
        ),
    )
    reporter_note: Optional[str] = None
    ai_confidence: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="AI classification confidence (not scientific verification)",
    )
    # Nearby incidents provided by Mukunda's incidents endpoint
    nearby_incident_ids: list[str] = Field(default_factory=list)


class EvidencePDFResponse(BaseModel):
    """
    Returned after PDF generation.
    The `export_id` can be used with GET /api/v1/exports/{id} to download.
    """

    export_id: str
    incident_id: str
    pdf_url: Optional[str] = Field(None, description="Presigned S3 URL (set by Preethi's AWS module)")
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    file_size_bytes: Optional[int] = None
    page_count: int = 0
    is_simulated_data: bool = False
    missing_data_fields: list[str] = Field(default_factory=list)
