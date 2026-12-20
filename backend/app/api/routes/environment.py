from fastapi import APIRouter, Request, Query, HTTPException

from ...ports.storage import utc_iso, utc_now
from ...environment.weather import fetch_environment


router = APIRouter(tags=["environment"])


@router.get("/environment")
async def environment(
    request: Request,
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
    label: str = Query("Unknown", max_length=100),
) -> dict:

    vision = getattr(request.app.state, "vision", None)

    status = {
        "environment": "aws" if request.app.state.aws_enabled else "local",
        "status": "operational",
        "aws": "configured" if request.app.state.aws_enabled else "unavailable",
        "cognito": "configured" if request.app.state.auth_enabled else "unavailable",
        "vision": "configured" if vision is not None else "unavailable",
        "pdf": "available",
        "exports": "available",
        "simulated": True,
        "seeded": False,
        "timestamp": utc_iso(utc_now()),
        "data_sources": ["local_sqlite", "local_storage"],
    }

    if lat is None and lon is None:
        return status

    if lat is None or lon is None:
        raise HTTPException(
            status_code=422,
            detail="Both latitude and longitude are required",
        )

    try:
        snapshot = await fetch_environment(
            lat=lat,
            lon=lon,
            label=label,
        )

        result = snapshot.model_dump(mode="json")

        # Disable forecasts until timestamp matching is corrected.
        result["weather"]["forecast_precipitation_mm"] = None
        result["weather"]["forecast_visibility_m"] = None
        result["aqi"]["forecast_pm2_5_ugm3"] = None
        result["aqi"]["forecast_aqi_us"] = None

        result["simulated"] = (
            snapshot.weather.is_simulated
            or snapshot.aqi.is_simulated
        )

        result["data_sources"] = [
            snapshot.weather.source,
            snapshot.aqi.source,
        ]

        result["timestamp"] = utc_iso(utc_now())
        result["data_kind"] = "model_based_estimate"
        result["disclaimer"] = (
            "Environmental readings are model-based estimates. "
            "Corroboration is heuristic and not scientific verification."
        )

        return {**status, **result}

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Environmental data could not be retrieved",
        )
