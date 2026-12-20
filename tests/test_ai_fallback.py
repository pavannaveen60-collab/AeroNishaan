import os

from backend.app.adapters.resilient_vision import ResilientVision
from backend.app.adapters.gemini import GeminiUnavailable
from backend.app.ports.vision import VisionAnalysis, VisionRelevance
from backend.app.ports.repositories import ReportCategory


class FakeBedrock:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def analyze(self, *args):
        if self.error:
            raise self.error
        return self.result


class FakeGemini:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def analyze(self, *args):
        if self.error:
            raise self.error
        return self.result


def result(category=ReportCategory.SMOKE, sources=("bedrock:test",)):
    return VisionAnalysis(
        category=category,
        confidence=None,
        relevance=VisionRelevance.RELEVANT,
        sources=sources,
    )


def test_bedrock_success(monkeypatch):
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    pipeline = ResilientVision(FakeBedrock(result=result()), FakeGemini(error=GeminiUnavailable("no")))
    assert pipeline.analyze(b"image", "image/jpeg").category == ReportCategory.SMOKE


def test_bedrock_429_falls_back_to_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    pipeline = ResilientVision(FakeBedrock(error=RuntimeError("429 quota exhausted")), FakeGemini(result=result(sources=("gemini:test",))))
    assert pipeline.analyze(b"image", "image/jpeg").sources == ("gemini:test",)


def test_bedrock_403_does_not_repeat_during_cooldown(monkeypatch):
    monkeypatch.setenv("GEMINI_ENABLED", "false")
    bedrock = FakeBedrock(error=RuntimeError("403 Forbidden"))
    pipeline = ResilientVision(bedrock)
    pipeline.analyze(b"image", "image/jpeg")
    bedrock.error = None
    preliminary = pipeline.analyze(b"image", "image/jpeg")
    assert preliminary.sources == ("aws-rekognition-preliminary",)


def test_both_unavailable_uses_rekognition_preliminary(monkeypatch):
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    pipeline = ResilientVision(
        FakeBedrock(error=RuntimeError("503 unavailable")),
        FakeGemini(error=GeminiUnavailable("unavailable")),
    )
    assessment = pipeline.analyze(b"image", "image/jpeg", {"rekognition_labels": [{"name": "Smoke"}]})
    assert assessment.category == ReportCategory.SMOKE
    assert assessment.sources == ("aws-rekognition-preliminary",)


def test_irrelevant_result_is_preserved(monkeypatch):
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    irrelevant = result(category=ReportCategory.IRRELEVANT, sources=("gemini:test",))
    pipeline = ResilientVision(FakeBedrock(error=RuntimeError("403")), FakeGemini(result=irrelevant))
    assert pipeline.analyze(b"image", "image/jpeg").category == ReportCategory.IRRELEVANT


def test_gemini_default_model_is_verified_flash_lite(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    from backend.app.adapters.gemini import GeminiVision
    vision = GeminiVision(api_key="test")
    assert vision.model == "gemini-3.5-flash-lite"
