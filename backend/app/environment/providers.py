# backend/app/environment/providers.py
# External data providers for weather and air quality.
# Uses HTTPX asynchronous requests with timeouts, retries, cache and provenance.

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Optional, TypedDict

import httpx

logger = logging.getLogger(__name__)

# ── Open-Meteo base URLs ───────────────────────────────────────────────────────
OPEN_METEO_WEATHER_BASE = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_AQI_BASE = "https://air-quality-api.open-meteo.com/v1/air-quality"

# ── Timeout configuration ──────────────────────────────────────────────────────
# Connection timeout, read timeout, and write timeout in seconds.
CONNECTION_TIMEOUT = 10.0
READ_TIMEOUT = 15.0

# ── Retry configuration ────────────────────────────────────────────────────────
MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 1.0  # exponential backoff start

# ── Cache configuration ────────────────────────────────────────────────────────
CACHE_TTL_SECONDS = 15 * 60  # 15 minutes initial cache TTL


# ── Type definitions for provenance ────────────────────────────────────────────


class Provenance(TypedDict, total=False):
    provider_name: str
    source_url: str
    source_type: str  # "modeled" or "station"
    valid_timestamp: str  # ISO 8601 UTC
    fetch_timestamp: str  # ISO 8601 UTC
    stale: bool
    units: dict[str, str]
    aqi_scale: str
    supported_fields: list[str]
    station_distance_km: Optional[float]


# ── Coordinate validation ──────────────────────────────────────────────────────


def validate_latitude(lat: float) -> float:
    """Validate latitude is in [-90, +90]. Returns clamped value."""
    if lat < -90.0:
        logger.warning("Latitude %s out of range, clamping to -90.0", lat)
        return -90.0
    if lat > 90.0:
        logger.warning("Latitude %s out of range, clamping to 90.0", lat)
        return 90.0
    return lat


def validate_longitude(lon: float) -> float:
    """Validate longitude is in [-180, +180]. Returns clamped value."""
    if lon < -180.0:
        logger.warning("Longitude %s out of range, clamping to -180.0", lon)
        return -180.0
    if lon > 180.0:
        logger.warning("Longitude %s out of range, clamping to 180.0", lon)
        return 180.0
    return lon


def coarse_geocell_key(lat: float, lon: float, precision: int = 3) -> str:
    """Produce a coarse geocell key for privacy-preserving caching.

    Precision of 3 gives ~111 km cells; 2 gives ~11 km; 1 gives ~111 km.
    Does not expose exact coordinates.
    """
    lat_c = round(lat, precision)
    lon_c = round(lon, precision)
    return f"geocell:{lat_c:.3f},{lon_c:.3f}"


# ── HTTP client with retries and timeouts ──────────────────────────────────────


class RetryConfig:
    """Configuration for bounded retries with exponential backoff."""

    max_retries: int
    base_backoff: float
    retryable_statuses: set[int]

    def __init__(
        self,
        max_retries: int = MAX_RETRIES,
        base_backoff: float = BASE_BACKOFF_SECONDS,
        retryable_statuses: set[int] | None = None,
    ):
        self.max_retries = max_retries
        self.base_backoff = base_backoff
        self.retryable_statuses = retryable_statuses or {429, 500, 502, 503, 504}

    async def _sleep(self, seconds: float) -> None:
        """Non-blocking sleep via asyncio."""
        import asyncio

        await asyncio.sleep(seconds)

    async def _request_with_retries(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> httpx.Response:
        """Execute HTTP request with retries and exponential backoff."""
        last_exception: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = await client.request(method, url, timeout=READ_TIMEOUT, **kwargs)
                if resp.status_code in self.retryable_statuses:
                    raise httpx.HTTPStatusError(
                        f"Status {resp.status_code}",
                        request=resp.request,
                        response=resp,
                    )
                return resp
            except (httpx.HTTPError, httpx.TimeoutException) as exc:
                last_exception = exc
                if attempt < self.max_retries:
                    # Exponential backoff: base * 2^attempt
                    backoff = self.base_backoff * (2 ** attempt)
                    logger.warning(
                        "Request attempt %d failed (%s), retrying in %.1fs: %s",
                        attempt + 1,
                        exc,
                        backoff,
                    )
                    await self._sleep(backoff)
                else:
                    logger.error(
                        "All %d retry attempts exhausted: %s",
                        self.max_retries + 1,
                        exc,
                    )
        raise last_exception


# ── Base provider class ──────────────────────────────────────────────────────


class BaseProvider:
    """Base class for all environmental data providers."""

    def __init__(self, retry_config: RetryConfig | None = None):
        self.retry_config = retry_config or RetryConfig()
        self._cache: dict[str, tuple[Any, float]] = {}  # key -> (data, expire_at)
        self._stale_cache: dict[str, tuple[Any, float]] = {}  # key -> (data, expire_at) for stale-while-error

    async def _get_cached(
        self, cache_key: str, max_age: float
    ) -> Optional[tuple[Any, bool]]:
        """Check cache. Returns (data, is_stale) or None if miss/expired."""
        now = time.time()

        # Check primary cache first
        if cache_key in self._cache:
            data, expire_at = self._cache[cache_key]
            if now < expire_at:
                # Cache hit, return with stale indicator if marked
                return data, False
            else:
                # Expired, remove
                del self._cache[cache_key]

        # Check stale-while-error cache
        if cache_key in self._stale_cache:
            data, expire_at = self._stale_cache[cache_key]
            if now < expire_at:
                # Stale data available (errored previously but has old data)
                return data, True
            else:
                del self._stale_cache[cache_key]

        return None

    async def _set_cached(
        self,
        cache_key: str,
        data: Any,
        ttl_seconds: int,
        *,
        stale: bool = False,
    ) -> None:
        """Set cache entry with TTL."""
        now = time.time()
        expire_at = now + ttl_seconds
        if stale:
            self._stale_cache[cache_key] = (data, expire_at)
        else:
            self._cache[cache_key] = (data, expire_at)


# ── Weather provider ─────────────────────────────────────────────────────────


class WeatherProvider(BaseProvider):
    """Open-Meteo weather forecast provider."""

    def __init__(self, retry_config: RetryConfig | None = None):
        super().__init__(retry_config)

    async def fetch(
        self,
        lat: float,
        lon: float,
        client: httpx.AsyncClient,
        observed_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Fetch current weather and hourly forecast from Open-Meteo.

        Returns dict with keys: temperature_2m, relative_humidity_2m,
        wind_speed_10m, wind_direction_10m, visibility.
        Values are modeled estimates, not station measurements.
        """
        # Validate coordinates
        lat = validate_latitude(lat)
        lon = validate_longitude(lon)

        cache_key = f"weather:{coarse_geocell_key(lat, lon)}"

        # Check cache
        cached = await self._get_cached(cache_key, CACHE_TTL_SECONDS)
        if cached is not None:
            data, is_stale = cached
            if is_stale:
                logger.info("Returning stale weather cache for (%s, %s)", lat, lon)
            return {"data": data, "stale": is_stale, "source_type": "modeled"}

        supported_vars = [
            "temperature_2m",
            "relative_humidity_2m",
            "wind_speed_10m",
            "wind_direction_10m",
            "visibility",
        ]

        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(supported_vars),
            "current": ",".join(supported_vars),
            "timezone": "UTC",
        }

        try:
            resp = await self.retry_config._request_with_retries(
                client, "GET", OPEN_METEO_WEATHER_BASE, params=params
            )
            resp.raise_for_status()
            body = resp.json()

            # Extract current and hourly data
            current = body.get("current", {})
            hourly = body.get("hourly", {})

            result: dict[str, Any] = {}
            for var in supported_vars:
                # Current value
                val = current.get(var)
                if val is not None:
                    if isinstance(val, list) and len(val) > 0:
                        result[var] = val[0]
                    else:
                        result[var] = float(val)
                else:
                    # Try hourly next value
                    vals = hourly.get(var)
                    if vals and len(vals) > 1:
                        result[var] = float(vals[1])
                    else:
                        result[var] = None

            # Set provenance
            now_utc = datetime.now(timezone.utc)
            provenance: Provenance = {
                "provider_name": "Open-Meteo",
                "source_url": OPEN_METEO_WEATHER_BASE,
                "source_type": "modeled",
                "valid_timestamp": now_utc.isoformat(),
                "fetch_timestamp": now_utc.isoformat(),
                "stale": False,
                "units": {
                    "temperature_2m": "°C",
                    "relative_humidity_2m": "%",
                    "wind_speed_10m": "m/s",
                    "wind_direction_10m": "degrees",
                    "visibility": "m",
                },
                "supported_fields": supported_vars,
            }

            # Cache the result
            await self._set_cached(cache_key, result, CACHE_TTL_SECONDS, stale=False)

            return {"data": result, "stale": False, "source_type": "modeled", "provenance": provenance}

        except Exception as exc:
            logger.warning("Weather provider failed for (%s, %s): %s", lat, lon, exc)
            # Return stale indicator for cache
            await self._set_cached(cache_key, {"error": str(exc)}, CACHE_TTL_SECONDS, stale=True)
            return {"data": None, "stale": True, "source_type": "modeled", "error": str(exc)}


# ── Air Quality provider ─────────────────────────────────────────────────────


class AirQualityProvider(BaseProvider):
    """Open-Meteo Air Quality provider."""

    def __init__(self, retry_config: RetryConfig | None = None):
        super().__init__(retry_config)

    async def fetch(
        self,
        lat: float,
        lon: float,
        client: httpx.AsyncClient,
        observed_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Fetch air quality data from Open-Meteo Air Quality API.

        Returns hourly pm2_5, pm10, us_aqi, european_aqi.
        Never confuse US AQI with European AQI.
        """
        # Validate coordinates
        lat = validate_latitude(lat)
        lon = validate_longitude(lon)

        cache_key = f"aqi:{coarse_geocell_key(lat, lon)}"

        # Check cache
        cached = await self._get_cached(cache_key, CACHE_TTL_SECONDS)
        if cached is not None:
            data, is_stale = cached
            if is_stale:
                logger.info("Returning stale AQI cache for (%s, %s)", lat, lon)
            return {"data": data, "stale": is_stale, "source_type": "modeled"}

        supported_vars = ["pm2_5", "pm10", "us_aqi", "european_aqi"]

        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(supported_vars),
            "timezone": "UTC",
        }

        try:
            resp = await self.retry_config._request_with_retries(
                client, "GET", OPEN_METEO_AQI_BASE, params=params
            )
            resp.raise_for_status()
            body = resp.json()

            # Extract current and hourly data
            current = body.get("current", {})
            hourly = body.get("hourly", {})

            result: dict[str, Any] = {}
            for var in supported_vars:
                val = current.get(var)
                if val is not None:
                    if isinstance(val, list) and len(val) > 0:
                        result[var] = val[0]
                    else:
                        result[var] = float(val)
                else:
                    # Try hourly next value
                    vals = hourly.get(var)
                    if vals and len(vals) > 1:
                        result[var] = float(vals[1])
                    else:
                        result[var] = None

            # Crucial: never confuse US AQI with European AQI
            # Store both but mark distinctly
            provenance: Provenance = {
                "provider_name": "Open-Meteo Air Quality",
                "source_url": OPEN_METEO_AQI_BASE,
                "source_type": "modeled",
                "valid_timestamp": datetime.now(timezone.utc).isoformat(),
                "fetch_timestamp": datetime.now(timezone.utc).isoformat(),
                "stale": False,
                "units": {
                    "pm2_5": "µg/m³",
                    "pm10": "µg/m³",
                    "us_aqi": "US EPA index",
                    "european_aqi": "European index",
                },
                "supported_fields": supported_vars,
                "aqi_scale": "us_aqi",  # Primary scale tracked
            }

            # Cache the result
            await self._set_cached(cache_key, result, CACHE_TTL_SECONDS, stale=False)

            return {"data": result, "stale": False, "source_type": "modeled", "provenance": provenance}

        except Exception as exc:
            logger.warning("AQI provider failed for (%s, %s): %s", lat, lon, exc)
            await self._set_cached(cache_key, {"error": str(exc)}, CACHE_TTL_SECONDS, stale=True)
            return {"data": None, "stale": True, "source_type": "modeled", "error": str(exc)}


# ── Unified provider interface ────────────────────────────────────────────────


async def fetch_environment(
    lat: float,
    lon: float,
    observed_at: datetime | None = None,
) -> dict[str, Any]:
    """Unified entry point to fetch both weather and air quality.

    Key behavior:
    - If weather succeeds but AQ fails, return valid weather and mark AQ unavailable.
    - Never fabricate missing values.
    - Uses HTTPX asynchronous requests with bounded retries.
    - Supports stale-while-error cache behavior.
    - Returns provenance with every source.

    Returns:
        dict with keys:
            - "weather": {data, stale, source_type, provenance} or None
            - "air_quality": {data, stale, source_type, provenance} or None
            - "any_failed": bool
    """
    import asyncio

    retry_config = RetryConfig()

    async with httpx.AsyncClient() as client:
        # Run weather and AQ independently so one failure doesn't block the other
        weather_task = asyncio.create_task(
            WeatherProvider(retry_config).fetch(lat, lon, client, observed_at)
        )
        aqi_task = asyncio.create_task(
            AirQualityProvider(retry_config).fetch(lat, lon, client, observed_at)
        )

        weather_result, aqi_result = await asyncio.gather(weather_task, aqi_task, return_exceptions=False)

    # Handle errors independently
    weather_ok = weather_result is not None and not weather_result.get("error")
    aqi_ok = aqi_result is not None and not aqi_result.get("error")

    any_failed = not (weather_ok and aqi_ok)

    # Build return structure
    result: dict[str, Any] = {
        "weather": weather_result.get("data") if weather_ok else None,
        "air_quality": aqi_result.get("data") if aqi_ok else None,
        "weather_stale": weather_result.get("stale", False) if weather_ok else True,
        "aqi_stale": aqi_result.get("stale", False) if aqi_ok else True,
        "weather_source_type": weather_result.get("source_type", "modeled") if weather_ok else "modeled",
        "aqi_source_type": aqi_result.get("source_type", "modeled") if aqi_ok else "modeled",
        "any_failed": any_failed,
    }

    # Add provenance if available
    if weather_result.get("provenance"):
        result["weather_provenance"] = weather_result["provenance"]
    if aqi_result.get("provenance"):
        result["aqi_provenance"] = aqi_result["provenance"]

    return result