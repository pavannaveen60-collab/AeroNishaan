# backend/app/environment/weather.py
# Fetches live weather and AQI from Open-Meteo (free, no API key).
# Public interface: fetch_environment(lat, lon, label) -> EnvironmentSnapshot

from __future__ import annotations
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from ..core.config import get_settings
from .schemas import AQISnapshot, EnvironmentSnapshot, WeatherSnapshot, ForecastReading

logger = logging.getLogger(__name__)

# ── Open-Meteo variable lists ──────────────────────────────────────────────────
_WEATHER_VARS = [
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "visibility",
    "cloud_cover",
    "surface_pressure",
    "weather_code",
]

_AQI_VARS = [
    "pm2_5",
    "pm10",
    "us_aqi",
    "nitrogen_dioxide",
    "ozone",
    "carbon_monoxide",
]


def _safe_first(data: dict[str, Any], key: str) -> Optional[float]:
    """Return data[key][0] safely; return None and log if missing."""
    val = data.get(key)
    if val is None:
        return None
    if isinstance(val, list):
        return val[0] if val else None
    return float(val)


def _future_indices(hourly: dict, now: datetime) -> list[tuple[int, datetime]]:
    result = []
    for index, raw in enumerate(hourly.get("time") or []):
        try:
            stamp = datetime.fromisoformat(raw)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp > now:
                result.append((index, stamp))
        except (ValueError, TypeError):
            continue
    return sorted(result, key=lambda item: item[1])


def _hourly_value(hourly: dict, key: str, index: int) -> Optional[float]:
    try:
        value = hourly[key][index]
        return float(value) if value is not None else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None


async def _fetch_weather(
    lat: float, lon: float, client: httpx.AsyncClient
) -> WeatherSnapshot:
    settings = get_settings()
    missing: list[str] = []

    try:
        resp = await client.get(
            settings.OPEN_METEO_BASE_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": ",".join(_WEATHER_VARS + ["precipitation_probability"]),
                "current": ",".join(_WEATHER_VARS),
                "forecast_days": 2,
                "timezone": "UTC",
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception as exc:
        logger.warning("Weather provider unavailable")
        return WeatherSnapshot(
            is_simulated=True,
            missing_fields=_WEATHER_VARS,
            source="Open-Meteo (unavailable – simulated fallback)",
        )

    current = body.get("current", {})
    hourly = body.get("hourly", {})

    def _get(key: str) -> Optional[float]:
        v = current.get(key)
        if v is None:
            missing.append(key)
        return float(v) if v is not None else None

    indices = _future_indices(hourly, datetime.now(timezone.utc))
    def _hourly_next(key: str) -> Optional[float]:
        return _hourly_value(hourly, key, indices[0][0]) if indices else None

    forecast = [
        ForecastReading(timestamp=stamp,
            temperature_c=_hourly_value(hourly, "temperature_2m", idx),
            visibility_m=_hourly_value(hourly, "visibility", idx),
            weather_code=_hourly_value(hourly, "weather_code", idx),
            precipitation_probability=_hourly_value(hourly, "precipitation_probability", idx))
        for idx, stamp in indices[::3][:6]
    ]

    return WeatherSnapshot(
        temperature_c=_get("temperature_2m"),
        apparent_temperature_c=_get("apparent_temperature"),
        relative_humidity_pct=_get("relative_humidity_2m"),
        precipitation_mm=_get("precipitation"),
        wind_speed_kmh=_get("wind_speed_10m"),
        wind_direction_deg=_get("wind_direction_10m"),
        wind_gusts_kmh=_get("wind_gusts_10m"),
        visibility_m=_get("visibility"),
        cloud_cover_pct=_get("cloud_cover"),
        surface_pressure_hpa=_get("surface_pressure"),
        weather_code=int(_get("weather_code")) if _get("weather_code") is not None else None,
        forecast_precipitation_mm=_hourly_next("precipitation"),
        forecast_visibility_m=_hourly_next("visibility"),
        forecast=forecast,
        fetched_at=datetime.now(timezone.utc),
        missing_fields=missing,
    )


async def _fetch_aqi(
    lat: float, lon: float, client: httpx.AsyncClient
) -> AQISnapshot:
    settings = get_settings()
    missing: list[str] = []

    try:
        resp = await client.get(
            settings.OPEN_METEO_AQI_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": ",".join(_AQI_VARS),
                "current": ",".join(_AQI_VARS),
                "forecast_days": 2,
                "timezone": "UTC",
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception as exc:
        logger.warning("Air quality provider unavailable")
        return AQISnapshot(
            is_simulated=True,
            missing_fields=_AQI_VARS,
            source="Open-Meteo Air Quality (unavailable – simulated fallback)",
        )

    current = body.get("current", {})
    hourly = body.get("hourly", {})

    def _get(key: str) -> Optional[float]:
        v = current.get(key)
        if v is None:
            missing.append(key)
        return float(v) if v is not None else None

    indices = _future_indices(hourly, datetime.now(timezone.utc))
    def _hourly_next(key: str) -> Optional[float]:
        return _hourly_value(hourly, key, indices[0][0]) if indices else None

    return AQISnapshot(
        pm2_5_ugm3=_get("pm2_5"),
        pm10_ugm3=_get("pm10"),
        aqi_us=_get("us_aqi"),
        no2_ugm3=_get("nitrogen_dioxide"),
        o3_ugm3=_get("ozone"),
        co_ugm3=_get("carbon_monoxide"),
        forecast_pm2_5_ugm3=_hourly_next("pm2_5"),
        forecast_aqi_us=_hourly_next("us_aqi"),
        fetched_at=datetime.now(timezone.utc),
        missing_fields=missing,
    )


async def fetch_environment(
    lat: float,
    lon: float,
    label: str = "Unknown",
) -> EnvironmentSnapshot:
    """
    Primary entry point consumed by:
      - GET /api/v1/environment  (Nishvesh's router)
      - POST /api/v1/incidents/{id}/pdf  (Nishvesh's evidence router)
      - Mukunda's incident pipeline (import and await directly)

    Returns an EnvironmentSnapshot with clearly labelled missing / simulated data.
    Never raises; falls back to simulated snapshot on network error.
    """
    async with httpx.AsyncClient() as client:
        weather, aqi = await asyncio.gather(
            _fetch_weather(lat, lon, client),
            _fetch_aqi(lat, lon, client),
        )

    score, notes = _compute_corroboration(weather, aqi)

    return EnvironmentSnapshot(
        latitude=lat,
        longitude=lon,
        location_label=label,
        weather=weather,
        aqi=aqi,
        corroboration_score=score,
        corroboration_notes=notes,
        fetched_at=datetime.now(timezone.utc),
    )


# asyncio is used inside fetch_environment – import here to avoid circular issues
import asyncio  # noqa: E402


# ── Corroboration scoring ──────────────────────────────────────────────────────

def _compute_corroboration(
    weather: WeatherSnapshot,
    aqi: AQISnapshot,
) -> tuple[float, list[str]]:
    """
    Heuristic 0–1 score indicating how well the environmental data
    corroborates a reported air-quality / visibility incident.

    Rules (additive weights that sum to 1.0 max):
      - PM2.5 > 35 µg/m³  → +0.25  (unhealthy for sensitive)
      - PM2.5 > 75 µg/m³  → +0.15 extra
      - AQI-US > 100       → +0.20
      - Visibility < 5 km  → +0.20
      - Humidity > 70 %    → +0.10  (promotes smog/haze)
      - Precipitation > 0  → −0.10  (rain washes out pollutants)
      - Wind > 25 km/h     → −0.10  (disperses pollutants)

    Label: heuristic estimate, not scientific measurement.
    """
    score = 0.0
    notes: list[str] = []

    pm = aqi.pm2_5_ugm3
    if pm is not None:
        if pm > 35:
            score += 0.25
            notes.append(f"PM2.5 {pm:.1f} µg/m³ > 35 (unhealthy-sensitive threshold)")
        if pm > 75:
            score += 0.15
            notes.append(f"PM2.5 {pm:.1f} µg/m³ > 75 (unhealthy threshold)")

    aqi_val = aqi.aqi_us
    if aqi_val is not None and aqi_val > 100:
        score += 0.20
        notes.append(f"US AQI {aqi_val:.0f} > 100 (unhealthy for sensitive groups)")

    vis = weather.visibility_m
    if vis is not None:
        vis_km = vis / 1000
        if vis_km < 5:
            score += 0.20
            notes.append(f"Visibility {vis_km:.1f} km < 5 km (haze/smog consistent)")

    rh = weather.relative_humidity_pct
    if rh is not None and rh > 70:
        score += 0.10
        notes.append(f"Humidity {rh:.0f}% > 70% (promotes smog/haze formation)")

    precip = weather.precipitation_mm
    if precip is not None and precip > 0:
        score -= 0.10
        notes.append(f"Precipitation {precip:.1f} mm (may wash out pollutants)")

    wind = weather.wind_speed_kmh
    if wind is not None and wind > 25:
        score -= 0.10
        notes.append(f"Wind {wind:.1f} km/h > 25 (disperses pollutants)")

    score = max(0.0, min(1.0, round(score, 3)))

    if not notes:
        notes.append("Insufficient environmental data to corroborate (ESTIMATED)")

    notes.append(
        "⚠ Corroboration score is a heuristic estimate, not scientific verification."
    )
    return score, notes
