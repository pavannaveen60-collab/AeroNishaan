from unittest.mock import Mock

import pytest

from backend.aws_integration.pipeline import (
    prepare_review_candidate,
    analyze_reviewed_image
)

from backend.aws_integration.schemas import ImageAnalysis


def mock_analysis(category="smoke", relevance="relevant"):
    return ImageAnalysis(
        relevance=relevance,
        image_quality="good",
        category=category,
        confidence="medium",
        visible_indicators=["Simulated plume"],
        classification_reason="Mock test",
        privacy_concerns=[],
        required_environmental_data=["PM2.5"],
        limitations=["Simulated response"]
    )


def test_prepare_review_candidate():

    redactor = Mock(return_value={
        "image_bytes": b"simulated redacted image",
        "faces_redacted": 1,
        "text_regions_redacted": 1
    })

    storage = Mock()

    storage.upload_review_image.return_value = {
        "key": "review/test.jpg"
    }

    result = prepare_review_candidate(
        b"original",
        "report-001",
        storage,
        redactor
    )

    assert result["status"] == "review"
    assert result["public_safe"] is False


def test_unauthorized_analysis():

    analyzer = Mock()

    with pytest.raises(PermissionError):
        analyze_reviewed_image(
            b"image",
            approved=False,
            analyzer=analyzer
        )

    analyzer.assert_not_called()


def test_environmental_image_analysis():

    result = analyze_reviewed_image(
        b"reviewed image",
        approved=True,
        analyzer=Mock(return_value=mock_analysis())
    )

    assert result["status"] == "review"
    assert result["requires_corroboration"] is True
    assert result["publishable"] is False


def test_irrelevant_image_rejected():

    result = analyze_reviewed_image(
        b"reviewed image",
        approved=True,
        analyzer=Mock(return_value=mock_analysis(
            category="irrelevant",
            relevance="irrelevant"
        ))
    )

    assert result["status"] == "rejected"
    assert result["publishable"] is False