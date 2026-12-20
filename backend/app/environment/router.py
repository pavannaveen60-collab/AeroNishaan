# backend/app/environment/router.py
# Serves GET /api/v1/environment
# Mukunda mounts this router in backend/app/main.py (see integration notes).

from fastapi import APIRouter, Query, HTTPException
from .schemas import EnvironmentSnapshot
from .weather import fetch_environment

router = APIRouter(prefix="/api/v1/environment", tags=["environment"])


@router.get(
    "",
    response_model=EnvironmentSnapshot,
    summary="Live weather and AQI for a coordinate",
    description=(
        "Returns current weather, air quality index, and an environmental "
        "corroboration score for the given latitude/longitude. "
        "Data is sourced from Open-Meteo (model-based estimates). "
        "Missing readings are listed in `missing_fields`; simulated fallback "
        "is flagged via `is_simulated`. "
        "Corroboration score is a heuristic estimate, not scientific verification."
    ),
)
async def get_environment(
    lat: float = Query(..., ge=-90, le=90, description="Latitude"),
    lon: float = Query(..., ge=-180, le=180, description="Longitude"),
    label: str = Query("Unknown", description="Human-readable location name"),
) -> EnvironmentSnapshot:
    try:
        return await fetch_environment(lat=lat, lon=lon, label=label)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Environment fetch failed: {exc}")
