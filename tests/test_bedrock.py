import json
from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image
from pydantic import ValidationError

from backend.aws_integration.bedrock import analyze_image


def sample_image():
    buffer = BytesIO()
    Image.new("RGB", (200, 200), "gray").save(
        buffer, format="JPEG"
    )
    return buffer.getvalue()


def sample_response():
    return {
        "relevance": "relevant",
        "image_quality": "good",
        "category": "smoke",
        "confidence": "medium",
        "visible_indicators": ["Simulated smoke plume"],
        "classification_reason": "Simulated test observation",
        "privacy_concerns": [],
        "required_environmental_data": [
            "PM2.5",
            "Wind direction",
            "Visibility"
        ],
        "limitations": [
            "Simulated response for testing only"
        ]
    }


def mock_client(data):
    client = Mock()
    client.converse.return_value = {
        "stopReason": "end_turn",
        "output": {
            "message": {
                "content": [
                    {"text": json.dumps(data)}
                ]
            }
        }
    }
    return client


def test_valid_response():
    client = mock_client(sample_response())

    result = analyze_image(
        sample_image(),
        client=client
    )

    assert result.category == "smoke"
    assert result.confidence == "medium"
    client.converse.assert_called_once()


def test_irrelevant_image_response():
    data = sample_response()
    data["category"] = "irrelevant"
    data["relevance"] = "irrelevant"

    result = analyze_image(
        sample_image(),
        client=mock_client(data)
    )

    assert result.category == "irrelevant"


def test_invalid_category():
    data = sample_response()
    data["category"] = "unknown_category"

    with pytest.raises(ValidationError):
        analyze_image(
            sample_image(),
            client=mock_client(data)
        )


def test_invalid_confidence():
    data = sample_response()
    data["confidence"] = "100 percent"

    with pytest.raises(ValidationError):
        analyze_image(
            sample_image(),
            client=mock_client(data)
        )


def test_empty_image():
    client = Mock()

    with pytest.raises(ValueError):
        analyze_image(b"", client=client)

    client.converse.assert_not_called()


def test_missing_fields():
    data = sample_response()
    del data["classification_reason"]

    with pytest.raises(ValidationError):
        analyze_image(
            sample_image(),
            client=mock_client(data)
        )
