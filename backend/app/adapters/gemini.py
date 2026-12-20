import json
import os
from datetime import datetime, timezone

from ..ports.vision import VisionAnalysis, VisionRelevance
from ..ports.repositories import ReportCategory


class GeminiUnavailable(RuntimeError):
    pass


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return json.loads(text)


class GeminiVision:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            secret_id = os.getenv("GEMINI_API_KEY_SECRET_ARN")
            if secret_id:
                try:
                    import boto3
                    secret = boto3.client("secretsmanager").get_secret_value(SecretId=secret_id)["SecretString"]
                    try:
                        payload = json.loads(secret)
                        self.api_key = payload.get("api_key") or payload.get("GEMINI_API_KEY")
                    except json.JSONDecodeError:
                        self.api_key = secret
                except Exception:
                    self.api_key = None
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    def analyze(self, image: bytes, content_type: str = "image/jpeg", metadata: dict | None = None):
        if not self.api_key:
            raise GeminiUnavailable("Gemini fallback is not configured")
        try:
            from google import genai
        except ImportError as exc:
            raise GeminiUnavailable("Official google-genai SDK is unavailable") from exc

        prompt = """Analyze this privacy-approved environmental photograph.
Return JSON only with:
environmental_category (fog_or_mist, possible_smog_or_haze, smoke,
open_waste_burning, industrial_emissions, construction_dust,
vehicle_related_smoke, unclear, irrelevant), human_title, summary,
visible_indicators, relevance (relevant, irrelevant, unclear), limitations.
Do not identify people or exact sources. Do not estimate AQI or pollutant concentrations.
"""
        response_schema = {
            "type": "object",
            "properties": {
                "environmental_category": {"type": "string", "enum": ["fog_or_mist","possible_smog_or_haze","smoke","open_waste_burning","industrial_emissions","construction_dust","vehicle_related_smoke","unclear","irrelevant"]},
                "human_title": {"type": "string"},
                "summary": {"type": "string"},
                "visible_indicators": {"type": "array", "items": {"type": "string"}},
                "relevance": {"type": "string", "enum": ["relevant","irrelevant","unclear"]},
                "limitations": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["environmental_category","human_title","summary","visible_indicators","relevance","limitations"],
        }
        try:
            client = genai.Client(api_key=self.api_key)
            from google.genai import types
            response = client.models.generate_content(
                model=self.model,
                contents=[
                    prompt,
                    types.Part.from_bytes(data=image, mime_type=content_type),
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
            payload = _parse_json(response.text)
        except Exception as exc:
            raise GeminiUnavailable(str(exc)) from exc

        category_map = {
            "fog_or_mist": ReportCategory.FOG,
            "possible_smog_or_haze": ReportCategory.SMOG,
            "smoke": ReportCategory.SMOKE,
            "open_waste_burning": ReportCategory.OPEN_WASTE_BURNING,
            "industrial_emissions": ReportCategory.INDUSTRIAL_EMISSIONS,
            "construction_dust": ReportCategory.DUST,
            "vehicle_related_smoke": ReportCategory.VEHICLE_SMOKE,
            "unclear": ReportCategory.UNCLEAR,
            "irrelevant": ReportCategory.IRRELEVANT,
        }
        category = category_map.get(payload.get("environmental_category"), ReportCategory.UNCLEAR)
        relevance_map = {"relevant": VisionRelevance.RELEVANT, "irrelevant": VisionRelevance.IRRELEVANT}
        return VisionAnalysis(
            category=category,
            confidence=None,
            relevance=relevance_map.get(payload.get("relevance"), VisionRelevance.UNCLEAR),
            labels=tuple(payload.get("visible_indicators", [])),
            sources=(f"gemini:{self.model}",),
            timestamp=datetime.now(timezone.utc),
            visible_indicators=tuple(payload.get("visible_indicators", [])),
            classification_reason=payload.get("summary"),
            human_title=payload.get("human_title"),
            required_environmental_data=("Weather and air-quality context when available",),
            limitations=tuple(payload.get("limitations", ["Visual estimate only; not scientific verification.", "No source or authenticity claim."])),
        )
