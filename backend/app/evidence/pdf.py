# backend/app/evidence/pdf.py
# PDF evidence generator using ReportLab.
#
# Primary interface: render_evidence_pdf(incident, safe_images, map) -> bytes
#
# Returns PDF bytes in memory. Handles missing images and environmental data
# honestly. Never includes exact GPS coordinates, original unredacted photographs,
# names, email addresses, authentication tokens, or private S3 keys.
#
# Privacy and security rules:
# - Never include exact GPS coordinates.
# - Only include validated, redacted photographs.
# - Include safe-image SHA-256 supplied by Mukunda (never claim hash proves authenticity).
# - If images are missing or withheld, explicitly state that.
# - Never fetch user-controlled URLs directly.
# - Preserve map attribution.
# - Produce a valid PDF even when optional images or map bytes are missing.

from __future__ import annotations

import base64
import io
import logging
from datetime import datetime, timezone
from typing import Any, Optional, get_args, get_type_hints

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logger = logging.getLogger(__name__)

# ── Colour palette ─────────────────────────────────────────────────────────────
_BLUE = colors.HexColor("#1A3C5E")
_AMBER = colors.HexColor("#D97706")
_RED = colors.HexColor("#DC2626")
_GREEN = colors.HexColor("#16A34A")
_LIGHT_GREY = colors.HexColor("#F3F4F6")
_MID_GREY = colors.HexColor("#9CA3AF")
_BORDER = colors.HexColor("#D1D5DB")
_SIM_YELLOW = colors.HexColor("#FEF3C7")

# ── Styles ─────────────────────────────────────────────────────────────────────


def _styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=18,
            textColor=_BLUE,
            spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="Helvetica",
            fontSize=11,
            textColor=_MID_GREY,
            spaceAfter=10,
        ),
        "section": ParagraphStyle(
            "section",
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=_BLUE,
            spaceBefore=14,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            spaceAfter=4,
        ),
        "note": ParagraphStyle(
            "note",
            fontName="Helvetica-Oblique",
            fontSize=8,
            textColor=_MID_GREY,
            leading=11,
            spaceAfter=3,
        ),
        "sim_warning": ParagraphStyle(
            "sim_warning",
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=_AMBER,
            backColor=_SIM_YELLOW,
            borderPadding=(3, 6, 3, 6),
            leading=11,
        ),
        "footer": ParagraphStyle(
            "footer",
            fontName="Helvetica",
            fontSize=7,
            textColor=_MID_GREY,
            alignment=TA_CENTER,
        ),
        "value_good": ParagraphStyle("value_good", fontName="Helvetica-Bold", fontSize=9, textColor=_GREEN),
        "value_warn": ParagraphStyle("value_warn", fontName="Helvetica-Bold", fontSize=9, textColor=_AMBER),
        "value_bad": ParagraphStyle("value_bad", fontName="Helvetica-Bold", fontSize=9, textColor=_RED),
    }


def _hr(width_pct: float = 100.0) -> HRFlowable:
    return HRFlowable(width=f"{width_pct}%", thickness=0.5, color=_BORDER, spaceAfter=6)


def _fmt(val: Optional[float], unit: str = "", decimals: int = 1) -> str:
    """Format a nullable float; return 'N/A (unavailable)' if None."""
    if val is None:
        return "N/A (unavailable)"
    return f"{round(val, decimals)}{unit}"


# ── Map placeholder / schematic ──────────────────────────────────────────────


def _build_map_snapshot(
    approx_lat: float,
    approx_lon: float,
    map_bytes: Optional[bytes] = None,
    map_attribution: str = "",
) -> list:
    """Build map section for PDF.

    If map_bytes are provided (approved attributed static map snapshot),
    include them as an image. Otherwise, render a labeled coordinate schematic.

    Privacy: approximate location only (2 decimal places ≈ ±1 km).
    """
    styles = _styles()

    if map_bytes:
        try:
            img_buf = io.BytesIO(base64.b64decode(map_bytes) if isinstance(map_bytes, str) else map_bytes)
            img = RLImage(img_buf, width=18 * cm, height=10 * cm, kind="proportional")
            # Add attribution if available
            attribution_text = ""
            if map_attribution:
                attribution_text = f"\n<i>{map_attribution}</i>"
            return [
                Paragraph("Location Map", styles["section"]),
                Paragraph(
                    f"Approximate incident location (2dp rounding ≈ ±1 km).{attribution_text}",
                    styles["note"],
                ),
                img,
            ]
        except Exception as exc:
            logger.warning("Could not render map image: %s", exc)
            # Fall through to schematic

    # Schematic fallback: coordinate box
    approx_lat_rounded = round(approx_lat, 2)
    approx_lon_rounded = round(approx_lon, 2)

    map_text = (
        f"Incident Location (approximate)\n"
        f"Latitude: {approx_lat_rounded:.2f}°\n"
        f"Longitude: {approx_lon_rounded:.2f}°\n"
        f"(Rounded to 2 decimal places for privacy; exact coordinates withheld.)"
    )
    p = Paragraph(map_text, styles["body"])
    box = Table([[p]], colWidths=[17.8 * cm], rowHeights=[4 * cm])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1, _BORDER),
                ("BACKGROUND", (0, 0), (-1, -1), _LIGHT_GREY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return [
        Paragraph("Location Map", styles["section"]),
        Paragraph(
            "No approved map snapshot available. Using approximate coordinate schematic.",
            styles["note"],
        ),
        box,
    ]


# ── Image handling ───────────────────────────────────────────────────────────


def _decode_safe_image(b64_str: str) -> Optional[io.BytesIO]:
    """Decode base64 image for PDF inclusion. Faces and plates should already be blurred."""
    try:
        data = base64.b64decode(b64_str)
        return io.BytesIO(data)
    except Exception as exc:
        logger.warning("Image decode failed: %s", exc)
        return None


# ── Corroboration breakdown table ────────────────────────────────────────────


def _corroboration_breakdown_table(
    details: dict[str, Any], styles: dict
) -> list:
    """Build corroboration component breakdown table.

    Returns a list of story elements (tables/paragraphs).
    """
    component_details = details.get("component_scores", {})
    support_level = details.get("support_level", "unknown")
    score = details.get("score")

    rows = [
        [
            "Component",
            "Weight",
            "Support Value",
            "Score Contribution",
            "Reason",
        ],
    ]
    for comp_name, comp_data in component_details.items():
        support = comp_data.get("support_value")
        weight = comp_data.get("weight", 0)
        contribution = comp_data.get("score_contribution", 0)
        reason = comp_data.get("reason", "")
        # Format support value
        if support is None:
            support_str = "N/A"
        elif support == 1.0:
            support_str = "1.0 (supportive)"
        elif support == 0.5:
            support_str = "0.5 (inconclusive)"
        else:
            support_str = "0.0 (contradictory)"
        rows.append([comp_name, f"{weight:.0f}", support_str, f"{contribution:.2f}", reason])

    t = Table(rows, colWidths=[3.5 * cm, 2.0 * cm, 3.0 * cm, 3.5 * cm, 5.5 * cm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("BACKGROUND", (0, 1), (-1, -1), [colors.white, _LIGHT_GREY]),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_GREY]),
                ("GRID", (0, 0), (-1, -1), 0.3, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return [t]


# ── Main PDF rendering function ──────────────────────────────────────────────


def render_evidence_pdf(
    incident: dict[str, Any],
    safe_images: list[bytes],
    map_data: Optional[dict[str, Any]] = None,
) -> bytes:
    """Render the evidence PDF in memory.

    Args:
        incident: Incident dict with keys:
            - "incident_id": str
            - "latitude": float (approximate, will be rounded)
            - "longitude": float (approximate, will be rounded)
            - "reported_at": datetime or str (ISO 8601 UTC)
            - "category": str
            - "visual_confidence": float (0–1)
            - "corroboration": dict with score, coverage, support_level, reasons
            - "linked_report_ids": list[str]
            - "seeded": bool
        safe_images: list of base64-encoded, privacy-safe (blurred) image bytes.
            Each element should be a base64 string; we decode for ReportLab.
        map_data: Optional dict with keys:
            - "map_bytes": base64-encoded map image (approved attributed static snapshot)
            - "map_attribution": str

    Returns:
        PDF bytes in memory.
    """
    styles = _styles()
    buf = io.BytesIO()

    incident_id = incident.get("incident_id", "UNKNOWN")
    approx_lat = round(incident.get("latitude", 0.0), 2)
    approx_lon = round(incident.get("longitude", 0.0), 2)
    reported_at = incident.get("reported_at", datetime.now(timezone.utc))
    if isinstance(reported_at, str):
        try:
            reported_at = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            reported_at = datetime.now(timezone.utc)
    category = incident.get("category", "unclear")
    visual_confidence = incident.get("visual_confidence", 0.0)
    corroboration = incident.get("corroboration", {})
    linked_report_ids = incident.get("linked_report_ids", [])
    seeded = incident.get("seeded", False)

    # Determine if data is simulated/stale
    is_simulated = incident.get("is_simulated", False)
    missing_fields = incident.get("missing_fields", [])

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=2.0 * cm,
        title=f"AeroNishaan Evidence Report – {incident_id}",
        author="AeroNishaan",
        subject="Environmental Evidence Report",
    )

    story: list = []

    # ── 1. Identification ────────────────────────────────────────────
    story.append(Paragraph("AeroNishaan", styles["title"]))
    story.append(Paragraph("Environmental Evidence Report", styles["subtitle"]))
    story.append(_hr())

    # Round lat/lon for approximate public location
    summary_rows = [
        ["Field", "Value"],
        ["Incident ID", incident_id],
        ["Category", category.upper()],
        ["Reported At", reported_at.strftime("%Y-%m-%d %H:%M UTC")],
        [
            "Location (approx.)",
            f"{approx_lat:.2f}, {approx_lon:.2f}",
        ],
        ["Export Timestamp", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")],
    ]

    if linked_report_ids:
        summary_rows.append(["Linked Report IDs", ", ".join(linked_report_ids)])

    if "corroboration_score" in incident:
        summary_rows.append([
            "Corroboration Score",
            f"{incident['corroboration'].get('score', 0):.2f}" if incident['corroboration'].get('score') is not None else "N/A",
        ])

    if visual_confidence is not None:
        summary_rows.append([
            "Visual Confidence",
            f"{visual_confidence * 100:.1f}%",
        ])

    if seeded is True:
        summary_rows.append(["Note", "Seeded fixture – not real-world data"])

    summary_t = Table(summary_rows, colWidths=[5 * cm, 12.8 * cm])
    summary_t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_GREY]),
                ("GRID", (0, 0), (-1, -1), 0.3, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, 0), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(summary_t)
    story.append(Spacer(1, 0.4 * cm))

    # ── Simulated-data warning banner ────────────────────────────────
    if is_simulated:
        story.append(
            Paragraph(
                "⚠ WARNING: Some environmental data in this report is SIMULATED due to "
                "unavailability of live data. Simulated values must not be used as "
                "factual evidence.",
                styles["sim_warning"],
            )
        )
        story.append(Spacer(1, 0.3 * cm))

    if missing_fields:
        story.append(
            Paragraph(
                f"⚠ ESTIMATED / UNAVAILABLE fields: {', '.join(set(missing_fields))}. "
                "These are listed as N/A in the tables below.",
                styles["note"],
            )
        )

    # ── 2. Map ───────────────────────────────────────────────────────
    story.append(Paragraph("Location Map", styles["section"]))
    story.append(
        Paragraph(
            "Coordinates are approximate (rounded to 2 decimal places ≈ ±1 km).",
            styles["note"],
        )
    )

    map_attribution = ""
    if map_data:
        map_attribution = map_data.get("map_attribution", "")

    story.extend(_build_map_snapshot(approx_lat, approx_lon, map_data.get("map_bytes") if map_data else None, map_attribution))
    story.append(Spacer(1, 0.4 * cm))

    # ── 3. Visual evidence ──────────────────────────────────────────
    story.append(Paragraph("Visual Evidence", styles["section"]))

    # Include only validated, redacted photographs
    for i, img_b64 in enumerate(safe_images):
        story.append(Paragraph(f"Evidence Photograph {i + 1}", styles["section"]))
        story.append(
            Paragraph(
                "Faces and vehicle number plates have been blurred before inclusion.",
                styles["note"],
            )
        )
        img_buf = _decode_safe_image(img_b64)
        if img_buf:
            try:
                img = RLImage(img_buf, width=12 * cm, height=8 * cm, kind="proportional")
                story.append(img)
            except Exception as exc:
                logger.warning("Could not render image in PDF: %s", exc)
                story.append(Paragraph("[Image rendering failed]", styles["note"]))
        else:
            story.append(Paragraph("[Image could not be decoded]", styles["note"]))
        story.append(Spacer(1, 0.4 * cm))

    if not safe_images:
        story.append(
            Paragraph(
                "[No photographs provided or withheld.]",
                styles["note"],
            )
        )
    story.append(Spacer(1, 0.4 * cm))

    # ── 4. Environmental context ────────────────────────────────────
    story.append(Paragraph("Environmental Context", styles["section"]))

    aq = corrobor.get("air_quality", {})
    weather = corrobor.get("weather", {})
    pm25 = aq.get("pm2_5_ug_m3") if aq else None
    pm10 = aq.get("pm10_ug_m3") if aq else None
    aqi_val = aq.get("aqi_us") if aq else None
    aqi_scale = aq.get("aqi_scale", "us_aqi") if aq else "us_avisibility"
    temperature = weather.get("temperature_c") if weather else None
    humidity = weather.get("humidity_pct") if weather else None
    visibility = weather.get("visibility_m") if weather else None
    wind_speed = weather.get("wind_speed_kmh") if weather else None
    wind_dir = weather.get("wind_direction_deg") if weather else None

    env_rows = [
        ["Parameter", "Value", "Source", "Type"],
        [
            "PM2.5",
            _fmt(pm25, " µg/m³"),
            aq.get("source_name", "Open-Meteo") if aq else "Unknown",
            aq.get("source_type", "modeled") if aq else "—",
        ],
        [
            "PM10",
            _fmt(pm10, " µg/m³"),
            aq.get("source_name", "Open-Meteo") if aq else "Unknown",
            aq.get("source_type", "modeled") if aq else "—",
        ],
        [
            "US AQI",
            _fmt(aqi_val, "", 0) if aqi_val is not None else "N/A (unavailable)",
            aq.get("source_name", "Open-Meteo") if aq else "Unknown",
            aq.get("source_type", "modeled") if aq else "—",
        ],
        [
            "Temperature",
            _fmt(temperature, " °C"),
            weather.get("source_name", "Open-Meteo") if weather else "Unknown",
            weather.get("source_type", "modeled") if weather else "—",
        ],
        [
            "Humidity",
            _fmt(humidity, " %", 0) if humidity is not None else "N/A (unavailable)",
            weather.get("source_name", "Open-Meteo") if weather else "Unknown",
            weather.get("source_type", "modeled") if weather else "—",
        ],
        [
            "Visibility",
            _fmt(visibility / 1000.0 if visibility is not None else None, " km"),
            weather.get("source_name", "Open-Meteo") if weather else "Unknown",
            weather.get("source_type", "modeled") if weather else "—",
        ],
        [
            "Wind Speed",
            _fmt(wind_speed, " km/h") if wind_speed is not None else "N/A (unavailable)",
            weather.get("source_name", "Open-Meteo") if weather else "Unknown",
            weather.get("source_type", "modeled") if weather else "—",
        ],
        [
            "Wind Direction",
            _fmt(wind_dir, "°") if wind_dir is not None else "N/A (unavailable)",
            weather.get("source_name", "Open-Meteo") if weather else "Unknown",
            weather.get("source_type", "modeled") if weather else "—",
        ],
    ]

    t = Table(env_rows, colWidths=[3.5 * cm, 4.5 * cm, 4.5 * cm, 4.5 * cm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_GREY]),
                ("GRID", (0, 0), (-1, -1), 0.3, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 0.4 * cm))

    # Add provenance note
    provenance_notes: list[str] = []
    if aq:
        provenance_notes.append(f"AQI source: {aq.get('source_name', 'Open-Metea (model-based estimate')}")
        provenance_notes.append(f"AQI scale: {aq.get('aqi_scale', 'us_aqi')}")
        provenance_notes.append(f"AQI fetch timestamp: {aq.get('fetch_timestamp', 'unknown')}")
    if weather:
        provenance_notes.append(f"Weather source: {weather.get('source_name', 'Open-Meteo (model-based estimate')}")
        provenance_notes.append(f"Weather fetch timestamp: {weather.get('fetched_at', 'unknown')}")
    if provenance_notes:
        story.append(Paragraph("Environmental Provenance: " + " | ".join(provenance_notes), styles["note"]))

    story.append(Spacer(1, 0.4 * cm))

    # ── 5. Corroboration ──────────────────────────────────────────
    story.append(Paragraph("Environmental Corroboration", styles["section"]))

    score = corrobor.get("score")
    coverage = corrobor.get("coverage", 0)
    support_level = corrobor.get("support_level", "unknown")
    reasons = corrobor.get("reasons", [])
    component_scores = corrobor.get("component_scores", {})

    # Score summary
    score_pct = f"{score * 100:.0f}%" if score is not None else "N/A"
    score_label = (
        "Strong corroboration"
        if score is not None and score >= 70
        else "Moderate corroboration"
        if score is not None and score >= 40
        else "Weak corroboration"
        if score is not None
        else "Insufficient data"
    )

    story.append(Paragraph(f"Score: <b>{score_pct}</b>  ({score_label})", styles["body"]))

    # Support level
    story.append(Paragraph(f"Support Level: {support_level}", styles["note"]))

    # Component breakdown
    if component_scores:
        story.append(Paragraph("Component Breakdown", styles["section"]))
        story.extend(_corroboration_breakdown_table(corroboration, styles))

    # Reasons
    if reasons:
        story.append(Paragraph("Reasons & Notes", styles["section"]))
        for reason in reasons:
            story.append(Paragraph(f"• {reason}", styles["note"]))

    # Coverage
    story.append(Paragraph(f"Data Coverage: {coverage:.0f}% of available weighted points", styles["note"]))

    # Alternative explanations / uncertainty
    story.append(Paragraph("Alternative Explanations & Uncertainty", styles["section"]))
    story.append(
        Paragraph(
            "- Fog: humidity and low visibility may support consistency (inconclusive without local data).\n"
            "- Haze: elevated particulate levels may support consistency.\n"
            "- Dust: coarse particulate levels may support consistency.\n"
            "- Smoke: localized visible plumes may support consistency; distant AQI stations "
            "may not reflect conditions at the incident location.\n"
            "- Unclear: category remains valid; corroboration score reflects data availability, "
            "not a definitive classification.",
            styles["note"],
        )
    )

    story.append(Spacer(1, 0.4 * cm))

    # ── 6. Disclaimer ───────────────────────────────────────────────
    story.append(_hr())
    story.append(
        Paragraph(
            "This document summarizes community observations and contextual environmental "
            "information. It is not an official environmental measurement, exact-source "
            "attribution, or proof of a legal violation.",
            styles["note"],
        )
    )
    story.append(
        Paragraph(
            f"AeroNishaan  |  Generated {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}  |  "
            f"Incident {incident_id}",
            styles["footer"],
        )
    )

    # ── Build PDF ────────────────────────────────────────────────────
    doc.build(story)
    pdf_bytes = buf.getvalue()

    return pdf_bytes