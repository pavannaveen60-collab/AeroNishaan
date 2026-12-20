from io import BytesIO
from unittest.mock import Mock

from PIL import Image

from backend.aws_integration.rekognition import protect_image


def sample_image():
    buffer = BytesIO()
    Image.new("RGB", (200, 200), "white").save(
        buffer, format="JPEG"
    )
    return buffer.getvalue()


def test_face_redaction():
    client = Mock()

    client.detect_faces.return_value = {
        "FaceDetails": [
            {
                "BoundingBox": {
                    "Left": 0.2,
                    "Top": 0.2,
                    "Width": 0.3,
                    "Height": 0.3
                }
            }
        ]
    }

    client.detect_text.return_value = {
        "TextDetections": []
    }

    result = protect_image(
        sample_image(),
        client=client
    )

    assert result["faces_redacted"] == 1
    assert result["requires_review"] is True
    assert result["public_safe"] is False

    image = Image.open(BytesIO(result["image_bytes"]))
    assert max(image.getpixel((60, 60))) < 60


def test_no_detected_faces():
    client = Mock()

    client.detect_faces.return_value = {
        "FaceDetails": []
    }

    client.detect_text.return_value = {
        "TextDetections": []
    }

    result = protect_image(
        sample_image(),
        client=client
    )

    assert result["faces_redacted"] == 0
    assert result["requires_review"] is True
    assert result["public_safe"] is False
