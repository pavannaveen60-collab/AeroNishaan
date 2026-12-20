from ..ports.vision import VisionPort, VisionAnalysis, VisionConfidence, VisionRelevance
from ..ports.repositories import ReportCategory
from ...aws_integration.bedrock import analyze_image
from ...aws_integration.config import BEDROCK_MODEL_ID


class BedrockVision(VisionPort):
    def analyze(self, image, content_type, metadata=None):
        result = analyze_image(image)
        return VisionAnalysis(
            category=ReportCategory(result.category),
            confidence=VisionConfidence(result.confidence),
            relevance=VisionRelevance(result.relevance),
            sources=(BEDROCK_MODEL_ID,),
            limitations=("Visual estimate only; not scientific verification.",),
        )
