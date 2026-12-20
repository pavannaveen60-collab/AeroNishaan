# tests/environment/test_weather.py
"""
Tests for corroboration scoring and simulated-fallback behaviour.
Run with: pytest tests/environment/test_weather.py -v
"""

import pytest
from backend.app.environment.schemas import AQISnapshot, WeatherSnapshot
from backend.app.environment.weather import _compute_corroboration


def _make_weather(**kwargs) -> WeatherSnapshot:
    return WeatherSnapshot(**kwargs)


def _make_aqi(**kwargs) -> AQISnapshot:
    return AQISnapshot(**kwargs)


class TestCorroborationScoring:
    def test_no_data_returns_zero(self):
        score, notes = _compute_corroboration(_make_weather(), _make_aqi())
        assert score == 0.0
        assert any("Insufficient" in n for n in notes)

    def test_high_pm25_increases_score(self):
        score, _ = _compute_corroboration(
            _make_weather(),
            _make_aqi(pm2_5_ugm3=80.0),
        )
        # PM > 35 (+0.25) + PM > 75 (+0.15) = 0.40
        assert score == pytest.approx(0.40)

    def test_high_aqi_increases_score(self):
        score, _ = _compute_corroboration(
            _make_weather(),
            _make_aqi(aqi_us=150.0),
        )
        assert score == pytest.approx(0.20)

    def test_low_visibility_increases_score(self):
        score, _ = _compute_corroboration(
            _make_weather(visibility_m=2000.0),  # 2 km
            _make_aqi(),
        )
        assert score == pytest.approx(0.20)

    def test_high_humidity_increases_score(self):
        score, _ = _compute_corroboration(
            _make_weather(relative_humidity_pct=80.0),
            _make_aqi(),
        )
        assert score == pytest.approx(0.10)

    def test_rain_decreases_score(self):
        # PM + rain should partially cancel
        score, _ = _compute_corroboration(
            _make_weather(precipitation_mm=1.0),
            _make_aqi(pm2_5_ugm3=50.0),
        )
        # PM > 35 (+0.25) - rain (-0.10) = 0.15
        assert score == pytest.approx(0.15)

    def test_high_wind_decreases_score(self):
        score, _ = _compute_corroboration(
            _make_weather(wind_speed_kmh=30.0),
            _make_aqi(pm2_5_ugm3=50.0),
        )
        # PM > 35 (+0.25) - wind (-0.10) = 0.15
        assert score == pytest.approx(0.15)

    def test_score_clamped_to_one(self):
        score, _ = _compute_corroboration(
            _make_weather(visibility_m=500.0, relative_humidity_pct=85.0),
            _make_aqi(pm2_5_ugm3=100.0, aqi_us=200.0),
        )
        assert score <= 1.0

    def test_score_never_negative(self):
        score, _ = _compute_corroboration(
            _make_weather(precipitation_mm=5.0, wind_speed_kmh=50.0),
            _make_aqi(),
        )
        assert score >= 0.0

    def test_disclaimer_always_present(self):
        _, notes = _compute_corroboration(_make_weather(), _make_aqi())
        assert any("heuristic" in n.lower() for n in notes)


def test_forecasts_use_future_timestamps():
    from datetime import datetime, timezone
    from backend.app.environment.weather import _future_indices, _hourly_value
    hourly = {"time":["2026-12-19T00:00","2026-12-19T08:00","2026-12-19T09:00","2026-12-19T10:00"],
              "temperature_2m":[12,22,24,None]}
    future = _future_indices(hourly, datetime(2026,12,19,8,30,tzinfo=timezone.utc))
    assert [item[0] for item in future] == [2,3]
    assert _hourly_value(hourly,"temperature_2m",future[0][0]) == 24
    assert _hourly_value(hourly,"temperature_2m",future[1][0]) is None
    assert _hourly_value(hourly,"missing",0) is None
