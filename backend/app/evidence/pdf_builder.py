# backend/app/evidence/pdf_builder.py
# Builds the downloadable evidence PDF using ReportLab.
# Public function: generate_evidence_pdf(request, env_snapshot) -> (bytes, meta)

from __future__ import annotations

import base64
import io
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..core.config import get_settings
from ..environment.schemas import AQISnapshot, EnvironmentSnapshot, WeatherSnapshot
from .schemas import EvidencePDFRequest, EvidencePDFResponse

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


def _styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=18,
            textColor=_BLUE,
            spaceAfter=4,
            alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="Helvetica",
            fontSize=11,
            textColor=_MID_GREY,
            spaceAfter=10,
            alignment=TA_LEFT,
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


def _aqi_colour(aqi: Optional[float]) -> colors.Color:
    if aqi is None:
        return _MID_GREY
    if aqi <= 50:
        return _GREEN
    if aqi <= 100:
        return colors.HexColor("#84CC16")
    if aqi <= 150:
        return _AMBER
    if aqi <= 200:
        return _RED
    return colors.HexColor("#7C3AED")


def _hr(w: float = None) -> HRFlowable:
    return HRFlowable(width=w or "100%", thickness=0.5, color=_BORDER, spaceAfter=6)


def _fmt(val: Optional[float], unit: str = "", decimals: int = 1) -> str:
    if val is None:
        return "N/A (unavailable)"
    return f"{round(val, decimals)}{unit}"


def _weather_table(weather: WeatherSnapshot, s: dict) -> Table:
    rows = [
        ["Parameter", "Current", "1-hr Forecast", "Source"],
        [
            "Temperature",
            _fmt(weather.temperature_c, " °C"),
            "—",
            weather.source,
        ],
        [
            "Feels Like",
            _fmt(weather.apparent_temperature_c, " °C"),
            "—",
            "",
        ],
        [
            "Humidity",
            _fmt(weather.relative_humidity_pct, " %", 0),
            "—",
            "",
        ],
        [
            "Precipitation",
            _fmt(weather.precipitation_mm, " mm"),
            _fmt(weather.forecast_precipitation_mm, " mm"),
            "",
        ],
        [
            "Wind Speed",
            _fmt(weather.wind_speed_kmh, " km/h"),
            "—",
            "",
        ],
        [
            "Wind Gusts",
            _fmt(weather.wind_gusts_kmh, " km/h"),
            "—",
            "",
        ],
        [
            "Visibility",
            _fmt(
                weather.visibility_m / 1000 if weather.visibility_m is not None else None,
                " km",
            ),
            _fmt(
                weather.forecast_visibility_m / 1000 if weather.forecast_visibility_m is not None else None,
                " km",
            ),
            "",
        ],
        [
            "Cloud Cover",
            _fmt(weather.cloud_cover_pct, " %", 0),
            "—",
            "",
        ],
        [
            "Surface Pressure",
            _fmt(weather.surface_pressure_hpa, " hPa"),
            "—",
            "",
        ],
    ]

    t = Table(rows, colWidths=[3.8 * cm, 3.8 * cm, 3.8 * cm, 6.4 * cm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 1), (-1, -1), _LIGHT_GREY),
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
    return t


def _aqi_table(aqi: AQISnapshot, s: dict) -> Table:
    rows = [
        ["Pollutant", "Current", "1-hr Forecast", "WHO Guideline"],
        [
            "PM2.5",
            _fmt(aqi.pm2_5_ugm3, " µg/m³"),
            _fmt(aqi.forecast_pm2_5_ugm3, " µg/m³"),
            "15 µg/m³ (24-hr mean)",
        ],
        [
            "PM10",
            _fmt(aqi.pm10_ugm3, " µg/m³"),
            "—",
            "45 µg/m³ (24-hr mean)",
        ],
        [
            "US AQI",
            _fmt(aqi.aqi_us, "", 0),
            _fmt(aqi.forecast_aqi_us, "", 0),
            "≤50 Good",
        ],
        [
            "NO₂",
            _fmt(aqi.no2_ugm3, " µg/m³"),
            "—",
            "25 µg/m³ (24-hr mean)",
        ],
        [
            "O₃",
            _fmt(aqi.o3_ugm3, " µg/m³"),
            "—",
            "100 µg/m³ (8-hr mean)",
        ],
        [
            "CO",
            _fmt(aqi.co_ugm3, " µg/m³"),
            "—",
            "4000 µg/m³ (24-hr mean)",
        ],
    ]

    t = Table(rows, colWidths=[3.8 * cm, 3.8 * cm, 3.8 * cm, 6.4 * cm])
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
    return t


def _corroboration_bar_table(score: float, s: dict) -> Table:
    """Visual score bar: coloured cells indicate 0–1 score."""
    pct = int(score * 10)  # 0–10 cells filled
    bar_cells = []
    for i in range(10):
        if i < pct:
            if score >= 0.7:
                bg = _GREEN
            elif score >= 0.4:
                bg = _AMBER
            else:
                bg = _RED
        else:
            bg = _LIGHT_GREY
        bar_cells.append("")

    t = Table([bar_cells], colWidths=[1.65 * cm] * 10, rowHeights=[0.5 * cm])
    style_cmds = [
        ("GRID", (0, 0), (-1, -1), 0.5, colors.white),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]
    for i in range(10):
        if i < pct:
            if score >= 0.7:
                bg = _GREEN
            elif score >= 0.4:
                bg = _AMBER
            else:
                bg = _RED
        else:
            bg = _LIGHT_GREY
        style_cmds.append(("BACKGROUND", (i, 0), (i, 0), bg))
    t.setStyle(TableStyle(style_cmds))
    return t


def _build_map_placeholder(lat: float, lon: float, s: dict) -> list:
    """
    Static map placeholder.
    Replace with real map tile (Folium PNG export or Mukunda's map integration)
    when the mapping module is available.
    """
    map_text = (
        f"[MAP PLACEHOLDER]  Lat: {lat:.5f}, Lon: {lon:.5f}\n"
        "Replace this placeholder by calling the map rendering function "
        "from the frontend/map module (Pavan's feature/frontend-map branch)."
    )
    p = Paragraph(map_text, s["note"])
    box = Table([[p]], colWidths=[17.8 * cm], rowHeights=[2.5 * cm])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1, _BORDER),
                ("BACKGROUND", (0, 0), (-1, -1), _LIGHT_GREY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return [box]


def _decode_image(b64_str: str) -> Optional[io.BytesIO]:
    """Decode base64 image; return None on error."""
    try:
        data = base64.b64decode(b64_str)
        return io.BytesIO(data)
    except Exception as exc:
        logger.warning("Image decode failed: %s", exc)
        return None


def generate_evidence_pdf(
    request: EvidencePDFRequest,
    env: EnvironmentSnapshot,
) -> tuple[bytes, EvidencePDFResponse]:
    """
    Build the evidence PDF.

    Returns:
        (pdf_bytes, EvidencePDFResponse)

    Called by:
        - POST /api/v1/incidents/{id}/pdf  (Nishvesh's router)
        - Preethi's AWS module to upload the bytes to S3

    Privacy rules enforced:
        - Location is approximate (5-decimal places ≈ 1-metre precision, but
          the prompt says public locations must be approximate – round to 2dp).
        - Image is included only if `request.image_b64` is set; caller (Mukunda)
          must blur faces and plates before passing it here.
        - Simulated and estimated data are clearly labelled.
    """
    settings = get_settings()
    s = _styles()
    buf = io.BytesIO()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=2.0 * cm,
        title=f"AeroNishaan Evidence Report – {request.incident_id}",
        author="AeroNishaan",
        subject="Environmental Evidence Report",
    )

    story: list = []
    missing_all: list[str] = list(env.weather.missing_fields) + list(env.aqi.missing_fields)
    is_simulated = env.weather.is_simulated or env.aqi.is_simulated

    # ── Cover / Header ────────────────────────────────────────────────────
    story.append(Paragraph("AeroNishaan", s["title"]))
    story.append(Paragraph("Environmental Evidence Report", s["subtitle"]))
    story.append(_hr())

    # Incident summary table
    # Round lat/lon to 2dp for approximate public location
    approx_lat = round(request.latitude, 2)
    approx_lon = round(request.longitude, 2)

    summary_rows = [
        ["Field", "Value"],
        ["Incident ID", request.incident_id],
        ["Category", request.category.upper()],
        ["Reported At", request.reported_at.strftime("%Y-%m-%d %H:%M UTC")],
        ["Location (approx.)", f"{approx_lat}, {approx_lon}  |  {request.location_label}"],
        ["Report Generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")],
    ]
    if request.ai_confidence is not None:
        summary_rows.append([
            "AI Confidence",
            f"{request.ai_confidence * 100:.1f}%  ⚠ Not scientific verification",
        ])
    if request.reporter_note:
        summary_rows.append(["Reporter Note", request.reporter_note[:200]])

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
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(summary_t)
    story.append(Spacer(1, 0.4 * cm))

    # ── Simulated-data warning banner ─────────────────────────────────────
    if is_simulated:
        story.append(
            Paragraph(
                "⚠ WARNING: Some environmental data in this report is SIMULATED due to "
                "unavailability of live data. Simulated values must not be used as "
                "factual evidence.",
                s["sim_warning"],
            )
        )
        story.append(Spacer(1, 0.3 * cm))

    if missing_all:
        story.append(
            Paragraph(
                f"⚠ ESTIMATED / UNAVAILABLE fields: {', '.join(set(missing_all))}. "
                "These are listed as N/A in the tables below.",
                s["note"],
            )
        )

    # ── Map ───────────────────────────────────────────────────────────────
    story.append(Paragraph("Location Map", s["section"]))
    story.append(
        Paragraph(
            "Coordinates are approximate (rounded to 2 decimal places ≈ ±1 km).",
            s["note"],
        )
    )
    story.extend(_build_map_placeholder(approx_lat, approx_lon, s))
    story.append(Spacer(1, 0.4 * cm))

    # ── Privacy-safe photograph ────────────────────────────────────────────
    if request.image_b64:
        story.append(Paragraph("Evidence Photograph", s["section"]))
        story.append(
            Paragraph(
                "Faces and vehicle number plates have been blurred before inclusion.",
                s["note"],
            )
        )
        img_buf = _decode_image(request.image_b64)
        if img_buf:
            try:
                img = Image(img_buf, width=10 * cm, height=7 * cm, kind="proportional")
                story.append(img)
            except Exception as exc:
                logger.warning("Could not render image in PDF: %s", exc)
                story.append(Paragraph("[Image rendering failed]", s["note"]))
        else:
            story.append(Paragraph("[Image could not be decoded]", s["note"]))
        story.append(Spacer(1, 0.4 * cm))

    # ── Weather data ──────────────────────────────────────────────────────
    story.append(Paragraph("Weather Conditions", s["section"]))
    story.append(
        Paragraph(
            f"Source: {env.weather.source}  |  Fetched: {env.weather.fetched_at.strftime('%Y-%m-%d %H:%M UTC')}",
            s["note"],
        )
    )
    if env.weather.is_simulated:
        story.append(Paragraph("⚠ SIMULATED DATA – not based on live readings.", s["sim_warning"]))
    story.append(_weather_table(env.weather, s))
    story.append(Spacer(1, 0.4 * cm))

    # ── Air quality data ──────────────────────────────────────────────────
    story.append(Paragraph("Air Quality Index (AQI)", s["section"]))
    story.append(
        Paragraph(
            f"Source: {env.aqi.source}  |  Fetched: {env.aqi.fetched_at.strftime('%Y-%m-%d %H:%M UTC')}",
            s["note"],
        )
    )
    if env.aqi.is_simulated:
        story.append(Paragraph("⚠ SIMULATED DATA – not based on live readings.", s["sim_warning"]))
    story.append(_aqi_table(env.aqi, s))
    story.append(Spacer(1, 0.4 * cm))

    # ── Corroboration score ───────────────────────────────────────────────
    story.append(Paragraph("Environmental Corroboration Score", s["section"]))
    story.append(
        Paragraph(
            "⚠ Heuristic estimate only – not scientific verification. "
            "Score indicates how well environmental readings align with the incident category.",
            s["note"],
        )
    )

    score_pct = f"{env.corroboration_score * 100:.0f}%"
    score_label = (
        "Strong corroboration"
        if env.corroboration_score >= 0.7
        else "Moderate corroboration"
        if env.corroboration_score >= 0.4
        else "Weak corroboration"
    )
    story.append(
        Paragraph(
            f"Score: <b>{score_pct}</b>  ({score_label})",
            s["body"],
        )
    )
    story.append(_corroboration_bar_table(env.corroboration_score, s))
    story.append(Spacer(1, 0.2 * cm))

    for note in env.corroboration_notes:
        story.append(Paragraph(f"• {note}", s["note"]))

    story.append(Spacer(1, 0.4 * cm))

    # ── Nearby corroborating incidents ────────────────────────────────────
    if request.nearby_incident_ids:
        story.append(Paragraph("Nearby Corroborating Incidents", s["section"]))
        story.append(
            Paragraph(
                f"{len(request.nearby_incident_ids)} incident(s) reported within "
                f"{settings.CLUSTER_RADIUS_KM:.0f} km and "
                f"{settings.CLUSTER_TIME_WINDOW_HOURS}h of this location.",
                s["body"],
            )
        )
        for iid in request.nearby_incident_ids[:20]:  # cap at 20
            story.append(Paragraph(f"• {iid}", s["note"]))
        if len(request.nearby_incident_ids) > 20:
            story.append(
                Paragraph(
                    f"  … and {len(request.nearby_incident_ids) - 20} more.",
                    s["note"],
                )
            )
        story.append(Spacer(1, 0.4 * cm))

    # ── Disclaimer / footer ───────────────────────────────────────────────
    story.append(_hr())
    story.append(
        Paragraph(
            "DISCLAIMER: This report is generated automatically by AeroNishaan. "
            "Environmental data is sourced from Open-Meteo (model-based estimates, not station readings). "
            "AI confidence scores are not scientific measurements. "
            "Missing readings are marked N/A and must not be assumed or fabricated. "
            "Simulated data is clearly labelled. "
            "This report does not constitute legal evidence without independent verification. "
            "All timestamps are ISO 8601 UTC.",
            s["note"],
        )
    )
    story.append(
        Paragraph(
            f"AeroNishaan  |  Generated {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}  |  "
            f"Incident {request.incident_id}",
            s["footer"],
        )
    )

    doc.build(story)
    pdf_bytes = buf.getvalue()

    # ── Persist to disk (temp) ─────────────────────────────────────────────
    export_id = str(uuid.uuid4())
    os.makedirs(settings.PDF_OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(settings.PDF_OUTPUT_DIR, f"{export_id}.pdf")
    try:
        with open(out_path, "wb") as fh:
            fh.write(pdf_bytes)
        logger.info("Evidence PDF saved: %s (%d bytes)", out_path, len(pdf_bytes))
    except OSError as exc:
        logger.warning("Could not write PDF to disk: %s", exc)

    response = EvidencePDFResponse(
        export_id=export_id,
        incident_id=request.incident_id,
        generated_at=datetime.now(timezone.utc),
        file_size_bytes=len(pdf_bytes),
        page_count=doc.page,
        is_simulated_data=is_simulated,
        missing_data_fields=list(set(missing_all)),
        # pdf_url is set later by Preethi's S3 upload step
    )
    return pdf_bytes, response
