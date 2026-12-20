# backend/app/environment/schemas.py
# Pydantic models shared across the environment module.
# Mukunda's incident router and the evidence module both import EnvironmentSnapshot.

from __future__ import annotations
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class ForecastReading(BaseModel):
    timestamp: datetime
    temperature_c: Optional[float] = None
    visibility_m: Optional[float] = None
    weather_code: Optional[int] = None
    precipitation_probability: Optional[float] = None


class WeatherSnapshot(BaseModel):
    """Current + 1-hour forecast weather at a coordinate."""

    temperature_c: Optional[float] = Field(None, description="°C")
    apparent_temperature_c: Optional[float] = Field(None, description="°C")
    relative_humidity_pct: Optional[float] = Field(None, description="%")
    precipitation_mm: Optional[float] = Field(None, description="mm in last hour")
    wind_speed_kmh: Optional[float] = Field(None, description="km/h at 10 m")
    wind_direction_deg: Optional[float] = Field(None, description="Meteorological degrees")
    wind_gusts_kmh: Optional[float] = Field(None, description="km/h")
    visibility_m: Optional[float] = Field(None, description="metres")
    cloud_cover_pct: Optional[float] = Field(None, description="%")
    surface_pressure_hpa: Optional[float] = Field(None, description="hPa")
    weather_code: Optional[int] = Field(None, description="WMO weather interpretation code")

    # ── Next-hour forecast fields ──────────────────────────────────────────
    forecast_precipitation_mm: Optional[float] = None
    forecast_visibility_m: Optional[float] = None
    forecast: list[ForecastReading] = Field(default_factory=list)

    # ── Data-quality flags ────────────────────────────────────────────────
    # Open-Meteo returns model-based estimates, not station readings.
    source: str = "Open-Meteo (model-based estimate)"
    fetched_at: datetime = Field(default_factory=datetime.utcnow)
    is_simulated: bool = False
    missing_fields: list[str] = Field(default_factory=list)


class AQISnapshot(BaseModel):
    """Current + 1-hour forecast AQI at a coordinate."""

    pm2_5_ugm3: Optional[float] = Field(None, description="µg/m³")
    pm10_ugm3: Optional[float] = Field(None, description="µg/m³")
    aqi_us: Optional[float] = Field(None, description="US EPA AQI index")
    no2_ugm3: Optional[float] = Field(None, description="µg/m³")
    o3_ugm3: Optional[float] = Field(None, description="µg/m³")
    co_ugm3: Optional[float] = Field(None, description="µg/m³")

    # ── Next-hour forecast ─────────────────────────────────────────────────
    forecast_pm2_5_ugm3: Optional[float] = None
    forecast_aqi_us: Optional[float] = None

    source: str = "Open-Meteo Air Quality API (model-based estimate)"
    fetched_at: datetime = Field(default_factory=datetime.utcnow)
    is_simulated: bool = False
    missing_fields: list[str] = Field(default_factory=list)


class EnvironmentSnapshot(BaseModel):
    """
    Combined weather + AQI snapshot tied to a lat/lon.
    This is the primary type returned by GET /api/v1/environment
    and embedded into evidence PDFs.
    """

    latitude: float
    longitude: float
    location_label: str = "Unknown"
    weather: WeatherSnapshot
    aqi: AQISnapshot
    corroboration_score: float = Field(
        0.0,
        ge=0.0,
        le=1.0,
        description=(
            "0–1 score: how well environmental readings support the reported "
            "air-quality incident. Higher = stronger corroboration. "
            "This is a heuristic estimate, not a scientific measurement."
        ),
    )
    corroboration_notes: list[str] = Field(default_factory=list)
    fetched_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        json_schema_extra = {
            "example": {
                "latitude": 28.6139,
                "longitude": 77.209,
                "location_label": "New Delhi",
                "weather": {"temperature_c": 22.1, "relative_humidity_pct": 68},
                "aqi": {"pm2_5_ugm3": 95.3, "aqi_us": 170.0},
                "corroboration_score": 0.82,
                "corroboration_notes": ["High PM2.5 consistent with smog report"],
            }
        }
