# backend/app/environment/service.py
# Primary service interface for fetching environmental data.
# Exposes: async def fetch_environment(lat, lon, observed_at=None)
# Returns a validated EnvironmentSnapshot.

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from pydantic import BaseModel, Field, validator

from .schemas import EnvironmentSnapshot, WeatherSnapshot, AQISnapshot
from .providers import fetch_environment as _fetch_environment


async def fetch_environment(
    lat: float,
    lon: float,
    observed_at: datetime | None = None,
) -> EnvironmentSnapshot:
    """Primary entry point for fetching environmental data for a coordinate.

    Fetches current weather and air quality from Open-Meteo.
    If weather succeeds but AQ fails, returns valid weather and marks AQ information unavailable.
    Never fabricates missing values.

    Args:
        lat: Latitude in range [-90, +90].
        lon: Longitude in range [-180, +180].
        observed_at: Optional historical observation timestamp. If provided,
            only valid time-matched historical data is used; older/context-less
            data is marked unavailable.

    Returns:
        EnvironmentSnapshot with weather, AQI, corroboration score and provenance.
    """
    # Validate coordinates upfront (Pydantic V2 compatible)
    if lat < -90.0 or lat > 90.0:
        raise ValueError(f"Latitude {lat} out of range [-90, +90]")
    if lon < -180.0 or lon > 180.0:
        raise ValueError(f"Longitude {lon} out of range [-180, +180]")

    # Fetch weather and AQ independently
    raw = await _fetch_environment(lat, lon, observed_at=observed_at)

    # Build WeatherSnapshot from raw weather data
    weather_data = raw.get("weather") if raw else None
    if weather_data and isinstance(weather_data, dict) and weather_data.get("data"):
        wd = weather_data["data"]
        weather = WeatherSnapshot(
            temperature_c=wd.get("temperature_2m"),
            relative_humidity_pct=wd.get("relative_humidity_2m"),
            wind_speed_kmh=wd.get("wind_speed_10m"),
            wind_direction_deg=wd.get("wind_direction_10m"),
            visibility_m=wd.get("visibility"),
            source=weather_data.get("source_type", "Open-Meteo (model-based estimate)"),
            is_simulated=weather_data.get("stale", False),
            missing_fields=[k for k in ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_direction_10m", "visibility"] if wd.get(k) is None],
        )
    else:
        # Fallback: minimal snapshot with everything unavailable
        weather = WeatherSnapshot(
            temperature_c=None,
            relative_humidity_pct=None,
            wind_speed_kmh=None,
            wind_direction_deg=None,
            visibility_m=None,
            source="Open-Meteo (unavailable)",
            is_simulated=True,
            missing_fields=["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_direction_10m", "visibility"],
        )

    # Build AQISnapshot from raw AQ data
    aqi_data = raw.get("air_quality") if raw else None
    if aqi_data and isinstance(aqi_data, dict) and aqi_data.get("data"):
        ad = aqi_data["data"]
        aqi = AQISnapshot(
            pm2_5_ugm3=ad.get("pm2_5"),
            pm10_ugm3=ad.get("pm10"),
            aqi_us=ad.get("us_aqi"),
            source=aqi_data.get("source_type", "Open-Meteo Air Quality (model-based estimate)"),
            is_simulated=aqi_data.get("stale", False),
            missing_fields=[k for k in ["pm2_5", "pm10", "us_aqi"] if ad.get(k) is None],
        )
    else:
        # Fallback: minimal snapshot with everything unavailable
        aqi = AQISnapshot(
            pm2_5_ugm3=None,
            pm10_ugm3=None,
            aqi_us=None,
            source="Open-Meteo Air Quality (unavailable)",
            is_simulated=True,
            missing_fields=["pm2_5", "pm10", "us_aqi"],
        )

    # Compute corroboration score
    from . import corroboration as _corr_module

    score, notes = _corr_module.corroborate(
        category="unknown",
        confidence=0.5,
        context={},
        independent_count=0,
    ) if weather_data or aqi_data else (0.0, ["Insufficient environmental data"])

    # Ensure notes reflect actual data availability
    if weather_data is None or aqi_data is None:
        notes.append("One or more data sources unavailable (partial failure handling)")

    # Build and return EnvironmentSnapshot
    return EnvironmentSnapshot(
        latitude=lat,
        longitude=lon,
        weather=weather,
        aqi=aqi,
        corroboration_score=score,
        corroboration_notes=notes,
        fetched_at=datetime.now(timezone.utc),
    )