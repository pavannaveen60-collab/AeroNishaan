# backend/app/environment/corroboration.py
# Explainable rule-based corroboration engine.
#
# Public interface: corroborate(category, confidence, context, independent_count)
#
# Initial weighted components:
#   - Visual consistency              → 40
#   - Air-quality context             → 25
#   - Weather/visibility              → 25
#   - Independent reports               → 10
#   - Total                               100
#
# Each available signal has a support value:
#   0 = contradictory
#   0.5 = inconclusive/partial
#   1 = supportive
#
# Score = 100 × supported weighted points / available weighted points
# Coverage = sum of available component weights
#
# Rules:
#   1. Missing signals are excluded from the denominator.
#   2. Missing data is NOT treated as contradictory.
#   3. If coverage < 60, never assign high support.
#   4. If no usable signals exist, return a nullable score.
#   5. Below 40 = low support
#   6. 40–69 = moderate support
#   7. 70+ = high support only when coverage is sufficient
#   8. Return individual component scores, reasons and provenance
#   9. Explain contradictions and uncertainty
#  10. Never describe this heuristic as a scientifically calibrated probability

from __future__ import annotations

from typing import Optional, Tuple, Dict, Any, List

# Component weights summing to 100
COMPONENT_WEIGHTS: Dict[str, float] = {
    "visual_consistency": 40.0,
    "air_quality_context": 25.0,
    "weather_visibility": 25.0,
    "independent_reports": 10.0,
}


def corroborate(
    category: str,
    confidence: float,
    context: dict[str, Any],
    independent_count: int,
) -> Tuple[Optional[float], Dict[str, Any]]:
    """Calculate explainable corroboration score and details.

    Args:
        category: Incident category (fog, haze, dust, smoke, unclear, etc.)
        confidence: AI/classifier confidence (0–1), not used in score calc
            but included for interface compatibility.
        context: Dict with available environmental signals. Expected keys:
            - "visibility_m": float or None
            - "humidity_pct": float or None
            - "pm2_5_ug_m3": float or None
            - "pm10_ug_m3": float or None
            - "wind_speed_m_s": float or None
            - "wind_direction_deg": float or None
            - "aqi_us": float or None
            - "temperature_c": float or None
        independent_count: Number of independent reports supporting this incident.

    Returns:
        Tuple of (score, details):
            - score: Optional[float] = None if no usable signals, else 0–100
            - details: Dict with keys:
                - "score": the corroboration score (0–100) or None
                - "coverage": sum of available component weights (0–100)
                - "component_scores": dict of per-component scores (0, 0.5, 1 or None)
                - "support_level": "low" | "moderate" | "high" | "insufficient"
                - "reasons": list of human-readable reason strings
                - "coverage_details": dict explaining which components were available
    """
    # Extract signals from context
    visibility_m: Optional[float] = context.get("visibility_m")
    humidity_pct: Optional[float] = context.get("humidity_pct")
    pm25: Optional[float] = context.get("pm2_5_ug_m3")
    pm10: Optional[float] = context.get("pm10_ug_m3")
    wind_speed_m_s: Optional[float] = context.get("wind_speed_m_s")
    wind_direction_deg: Optional[float] = context.get("wind_direction_deg")
    aqi_us: Optional[float] = context.get("aqi_us")
    temperature_c: Optional[float] = context.get("temperature_c")

    # --- Component scoring ---
    # Each component returns a support value: 0, 0.5, 1, or None (unavailable)

    # 1. Visual consistency (weight 40)
    #    - Fog: low visibility + high humidity may support
    #    - Haze: low visibility supports
    #    - Smoke: visible plumes (low visibility may support)
    #    - Dust: not typically supported by visibility alone
    vis_score, vis_reason = _score_visual_consistency(
        category=category, visibility_m=visibility_m, humidity_pct=humidity_pct
    )

    # 2. Air-quality context (weight 25)
    #    - PM2.5 / PM10 elevated supports categories: haze, dust, smoke
    #    - US AQI > 100 supports unhealthy categories
    aqi_score, aqi_reason = _score_air_quality_context(
        pm25=pm25, pm10=pm10, aqi_us=aqi_us, category=category
    )

    # 3. Weather/visibility (weight 25)
    #    - Low visibility supports fog/haze/smoke
    #    - High wind disperses -> contradictory
    #    - High humidity promotes smog/haze -> supportive
    weather_score, weather_reason = _score_weather_visibility(
        visibility_m=visibility_m,
        humidity_pct=humidity_pct,
        wind_speed_m_s=wind_speed_m_s,
        category=category,
    )

    # 4. Independent reports (weight 10)
    #    - More independent reports = more support
    #    - Score: 0 if 0 reports, 1 if >0 reports (capped at weight 10)
    if independent_count > 0:
        indep_score = 1.0  # full weight credit for having at least one independent report
        indep_reason = f"{independent_count} independent report(s) support this incident"
    else:
        indep_score = 0.0
        indep_reason = "No independent reports available"

    # --- Calculate score and coverage ---
    # Map support values (0, 0.5, 1) to weighted points
    # support_value: 0 → 0 points, 0.5 → half weight, 1 → full weight

    component_data: Dict[str, Dict[str, Any]] = {
        "visual_consistency": {
            "weight": COMPONENT_WEIGHTS["visual_consistency"],
            "support_value": vis_score,  # 0, 0.5, or 1
            "score_contribution": vis_score * COMPONENT_WEIGHTS["visual_consistency"]
            if vis_score is not None
            else 0,
            "reason": vis_reason,
        },
        "air_quality_context": {
            "weight": COMPONENT_WEIGHTS["air_quality_context"],
            "support_value": aqi_score,  # 0, 0.5, or 1
            "score_contribution": aqi_score * COMPONENT_WEIGHTS["air_quality_context"]
            if aqi_score is not None
            else 0,
            "reason": aqi_reason,
        },
        "weather_visibility": {
            "weight": COMPONENT_WEIGHTS["weather_visibility"],
            "support_value": weather_score,  # 0, 0.5, or 1
            "score_contribution": (
                weather_score * COMPONENT_WEIGHTS["weather_visibility"]
                if weather_score is not None
                else 0
            ),
            "reason": weather_reason,
        },
        "independent_reports": {
            "weight": COMPONENT_WEIGHTS["independent_reports"],
            "support_value": indep_score,  # 0 or 1
            "score_contribution": indep_score * COMPONENT_WEIGHTS["independent_reports"],
            "reason": indep_reason,
        },
    }

    # Calculate total supported weighted points and available weighted points
    total_supported = sum(
        cd["score_contribution"] for cd in component_data.values()
    )

    # Determine which components are available (have a non-None support value)
    available_weights: List[float] = []
    for cd in component_data.values():
        if cd["support_value"] is not None:
            available_weights.append(cd["weight"])

    total_available = sum(available_weights) if available_weights else 0

    # Rule 4: If no usable signals exist, return nullable score
    if total_available == 0:
        return None, {
            "score": None,
            "coverage": 0.0,
            "component_scores": {
                k: {"support_value": None, "reason": v["reason"]}
                for k, v in component_data.items()
            },
            "support_level": "insufficient",
            "reasons": ["No usable environmental signals available for corroboration"],
            "coverage_details": {
                k: {"available": False, "support_value": None}
                for k in component_data.keys()
            },
        }

    # Calculate raw score: 100 × supported / available
    raw_score = (total_supported / total_available) if total_available > 0 else 0.0

    # Rule 3: If coverage < 60, never assign high support
    # Rule 7: 70+ = high support only when coverage is sufficient
    # Rule 5: Below 40 = low support
    # Rule 6: 40–69 = moderate support

    coverage_pct = (total_available / 100.0) * 100  # as percentage of total weight

    # Determine support level
    if raw_score >= 70 and coverage_pct >= 60:
        support_level = "high"
    elif raw_score >= 40 and coverage_pct >= 60:
        support_level = "moderate"
    else:
        support_level = "low"

    # Build component_scores for output
    component_scores: Dict[str, Any] = {}
    for k, cd in component_data.items():
        component_scores[k] = {
            "support_value": cd["support_value"],
            "weight": cd["weight"],
            "score_contribution": cd["score_contribution"],
            "reason": cd["reason"],
        }

    # Build reasons list
    reasons: List[str] = []
    for cd in component_data.values():
        if cd["support_value"] == 0:
            reasons.append(f"Contradictory: {cd['reason']}")
        elif cd["support_value"] == 0.5:
            reasons.append(f"Inconclusive: {cd['reason']}")
        elif cd["support_value"] == 1:
            reasons.append(f"Supportive: {cd['reason']}")

    # Add coverage note
    reasons.append(
        f"Coverage: {coverage_pct:.0f}% of {total_available:.0f} available weighted points "
        f"({len(available_weights)}/{len(component_data)} components)"
    )

    # Construct final score (0–100 scale), rounded
    final_score = round(raw_score, 2) if raw_score is not None else None

    details: Dict[str, Any] = {
        "score": final_score,
        "coverage": round(coverage_pct, 1),
        "component_scores": component_scores,
        "support_level": support_level,
        "reasons": reasons,
        "coverage_details": {
            k: {
                "available": v["support_value"] is not None,
                "support_value": v["support_value"],
                "weight": v["weight"],
            }
            for k, v in component_data.items()
        },
    }

    # Rule 3 clamp: if coverage < 60, cap support level at moderate at best
    if coverage_pct < 60:
        # Can't be "high"; ensure it's at most "moderate" or "low"
        if support_level == "high":
            support_level = "moderate" if raw_score >= 40 else "low"

    return final_score, details


def _score_visual_consistency(
    category: str, visibility_m: Optional[float], humidity_pct: Optional[float]
) -> Tuple[Optional[float], str]:
    """Score visual consistency component (weight 40).

    Support values:
        1 = supportive (conditions match category)
        0.5 = inconclusive/partial
        0 = contradictory
    """
    # If visibility is unavailable, we can't score visual consistency
    if visibility_m is None:
        return None, "Visibility data unavailable – visual consistency cannot be assessed"

    vis_km = visibility_m / 1000.0  # convert to km

    cat = (category or "").lower()

    # Fog: very low visibility (< 1 km) + high humidity
    if cat == "fog":
        if vis_km < 1.0 and humidity_pct is not None and humidity_pct > 70:
            return 1.0, "Very low visibility (< 1 km) with high humidity supports fog conditions"
        if vis_km < 3.0:
            return 0.5, "Low visibility supports fog, but humidity data insufficient"
        return 0, "Visibility too high for fog conditions"

    # Haze: low visibility (1–5 km) + possibly high humidity
    if cat == "haze":
        if vis_km < 5.0 and vis_km > 1.0:
            if humidity_pct is not None and humidity_pct > 70:
                return 1.0, "Low visibility (1–5 km) with high humidity supports haze"
            return 0.8, "Low visibility supports haze conditions"
        if vis_km <= 1.0:
            return 0.5, "Very low visibility may indicate fog rather than haze"
        return 0, "Visibility too good for haze conditions"

    # Smoke: localized visible plumes (very low visibility)
    if cat == "smoke":
        if vis_km < 2.0:
            return 1.0, "Very low visibility supports smoke/ plume detection"
        return 0.5, "Visibility moderate; smoke may be present but not detected"
        return 0, "Visibility too good for smoke conditions"

    # Dust: coarse particulates; visibility may help but not primary
    if cat == "dust":
        if vis_km < 5.0:
            return 0.5, "Reduced visibility may support dust presence"
        return 0, "Visibility good; dust less likely"

    # Unclear or other: low visibility is generally supportive of poor visibility conditions
    if vis_km < 5.0:
        return 0.5, "Low visibility is consistent with reported conditions (inconclusive)"
    return 0, "Visibility too good for reported conditions"


def _score_air_quality_context(
    pm25: Optional[float], pm10: Optional[float], aqi_us: Optional[float], category: str
) -> Tuple[Optional[float], str]:
    """Score air-quality context component (weight 25).

    Support values:
        1 = supportive (elevated particulates/AQI match category)
        0.5 = inconclusive/partial
        0 = contradictory
    """
    cat = (category or "").lower()

    # Haze: elevated PM2.5/PM10 supports
    if cat == "haze":
        if pm25 is not None and pm25 > 35:
            return 1.0, f"PM2.5 {pm25:.1f} µg/m³ elevated supports haze conditions"
        if pm25 is not None and pm25 > 12:
            return 0.5, f"PM2.5 {pm25:.1f} µg/m³ mildly elevated, inconclusive for haze"
        if aqi_us is not None and aqi_us > 100:
            return 1.0, f"US AQI {aqi_us:.0f} > 100 supports haze"
        return 0, "No elevated AQI/PM data to support haze"

    # Dust: elevated PM10 (coarser particles) supports
    if cat == "dust":
        if pm10 is not None and pm10 > 50:
            return 1.0, f"PM10 {pm10:.1f} µg/m³ elevated supports dust conditions"
        if pm10 is not None and pm10 > 30:
            return 0.5, f"PM10 {pm10:.1f} µg/m³ mildly elevated, inconclusive for dust"
        return 0, "No elevated PM10 data to support dust"

    # Smoke: localized PM may support but AQI station may not reflect
    if cat == "smoke":
        # Smoke is localized; distant station AQI may not match
        # This is handled by the critical safety rule in clustering
        if pm25 is not None and pm25 > 35:
            return 0.5, f"PM2.5 {pm25:.1f} µg/m³ elevated but may be from distant source"
        return 0.5, "No strong AQI data; smoke report treated as inconclusive without local data"
        return 0, "No AQI data to support smoke"

    # Unclear: any available AQI data is inconclusive but not contradictory
    if pm25 is not None or pm10 is not None or aqi_us is not None:
        return 0.5, "Air quality data available but inconclusive for category"

    return None, "No air quality data available"


def _score_weather_visibility(
    visibility_m: Optional[float],
    humidity_pct: Optional[float],
    wind_speed_m_s: Optional[float],
    category: str,
) -> Tuple[Optional[float], str]:
    """Score weather/visibility component (weight 25).

    Support values:
        1 = supportive
        0.5 = inconclusive/partial
        0 = contradictory
    """
    cat = (category or "").lower()
    vis_km = (visibility_m / 1000.0) if visibility_m is not None else None

    # Low visibility supports fog, haze, smoke
    if vis_km is not None:
        if vis_km < 2.0:
            return 1.0, f"Very low visibility ({vis_km:.1f} km) strongly supports conditions"
        if vis_km < 5.0:
            if humidity_pct is not None and humidity_pct > 70:
                return 1.0, f"Low visibility ({vis_km:.1f} km) with high humidity supports conditions"
            return 0.8, f"Low visibility ({vis_km:.1f} km) supports conditions"
        if vis_km >= 10.0:
            # Good visibility - check for contradiction
            if wind_speed_m_s is not None and wind_speed_m_s > 15:
                return 0, f"Good visibility ({vis_km:.1f} km) with strong wind ({wind_speed_m_s:.1f} m/s) disperses pollutants"
            return 0.5, "Good visibility but conditions may still persist"
    else:
        # No visibility data
        if wind_speed_m_s is not None and wind_speed_m_s > 15:
            return 0.5, "No visibility data but strong wind suggests dispersion"
        return None, "No visibility data available"

    # Wind contradiction: strong wind disperses pollutants
    if wind_speed_m_s is not None:
        if wind_speed_m_s > 15 and vis_km is not None and vis_km >= 5.0:
            return 0, f"Strong wind ({wind_speed_m_s:.1f} m/s) contradicts persistent haze/fog/smoke"

    if humidity_pct is not None and humidity_pct > 70 and vis_km is not None and vis_km < 5.0:
        return 1.0, f"High humidity ({humidity_pct:.0f}%) with low visibility supports haze/smog formation"

    return 0.5, "Inconclusive weather/visibility signal"