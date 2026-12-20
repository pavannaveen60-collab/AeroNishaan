import os
import time

from ..ports.vision import VisionAnalysis, VisionRelevance
from ..ports.repositories import ReportCategory
from .bedrock import BedrockVision
from .gemini import GeminiUnavailable, GeminiVision


class ResilientVision:
    def __init__(self, bedrock=None, gemini=None):
        self.bedrock = bedrock or BedrockVision()
        self.gemini = gemini
        self._throttle_until = 0.0
        self._gemini_requests = []

    def analyze(self, image: bytes, content_type: str, metadata: dict | None = None):
        now = time.monotonic()
        if now >= self._throttle_until:
            try:
                return self.bedrock.analyze(image, content_type, metadata)
            except Exception as exc:
                text = f"{exc}".lower()
                transient = (
                    "429" in text or "403" in text or "throttl" in text or "quota" in text
                    or "timeout" in text or "timed out" in text
                    or any(code in text for code in ("500", "502", "503", "504"))
                    or "service unavailable" in text
                )
                if transient:
                    self._throttle_until = time.monotonic() + 300
        if os.getenv("GEMINI_ENABLED", "false").lower() == "true":
            try:
                gemini_now = time.monotonic()
                self._gemini_requests = [timestamp for timestamp in self._gemini_requests if gemini_now - timestamp < 60]
                if len(self._gemini_requests) >= 15:
                    raise GeminiUnavailable("Gemini 15 RPM limit reached; retry later")
                gemini = self.gemini or GeminiVision()
                result = gemini.analyze(image, content_type, metadata)
                self._gemini_requests.append(gemini_now)
                return result
            except GeminiUnavailable:
                pass
        return self._preliminary(metadata)

    @staticmethod
    def _preliminary(metadata: dict | None):
        metadata = metadata or {}
        labels = metadata.get("rekognition_labels") or []
        names = {
            str(label.get("name", "") if isinstance(label, dict) else label).lower()
            for label in labels
        }
        relevant = {"smoke", "smog", "fog", "mist", "haze", "dust", "fire", "factory", "construction"}
        if names & relevant:
            category = ReportCategory.SMOKE if names & {"smoke", "fire"} else ReportCategory.UNCLEAR
            relevance = VisionRelevance.RELEVANT
        elif names:
            category = ReportCategory.UNCLEAR
            relevance = VisionRelevance.UNCLEAR
        else:
            category = ReportCategory.UNCLEAR
            relevance = VisionRelevance.UNCLEAR
        return VisionAnalysis(
            category=category,
            confidence=None,
            relevance=relevance,
            sources=("aws-rekognition-preliminary",),
            visible_indicators=tuple(sorted(names)),
            classification_reason="AWS Rekognition preliminary assessment; multimodal AI unavailable.",
            limitations=("Preliminary AWS-native assessment only.", "Not an environmental source determination."),
        )
