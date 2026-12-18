from typing import Literal
from pydantic import BaseModel, ConfigDict


class ImageAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relevance: Literal["relevant", "irrelevant", "unclear"]

    image_quality: Literal["good", "poor", "unclear"]

    category: Literal[
        "fog",
        "smog",
        "smoke",
        "dust",
        "unclear",
        "irrelevant"
    ]

    confidence: Literal["low", "medium", "high"]

    visible_indicators: list[str]
    classification_reason: str
    privacy_concerns: list[str]
    required_environmental_data: list[str]
    limitations: list[str]
