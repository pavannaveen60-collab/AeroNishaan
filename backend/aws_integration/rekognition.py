from io import BytesIO

import boto3
from PIL import Image, ImageOps, ImageDraw

from .config import AWS_REGION


def redact_region(image, box):
    width, height = image.size

    padding = 0.15

    x1 = max(0, int(
        (box["Left"] - box["Width"] * padding) * width
    ))

    y1 = max(0, int(
        (box["Top"] - box["Height"] * padding) * height
    ))

    x2 = min(width, int(
        (box["Left"] + box["Width"] * (1 + padding)) * width
    ))

    y2 = min(height, int(
        (box["Top"] + box["Height"] * (1 + padding)) * height
    ))

    if x2 <= x1 or y2 <= y1:
        raise ValueError("Invalid redaction region")

    draw = ImageDraw.Draw(image)
    draw.rectangle(
        (x1, y1, x2, y2),
        fill=(30, 30, 30)
    )


def protect_image(image_bytes: bytes, client=None):

    if not image_bytes:
        raise ValueError("Empty image")

    with Image.open(BytesIO(image_bytes)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")

    image.thumbnail((1920, 1920))

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    clean_bytes = buffer.getvalue()

    if client is None:
        client = boto3.client(
            "rekognition",
            region_name=AWS_REGION
        )

    faces = client.detect_faces(
        Image={"Bytes": clean_bytes},
        Attributes=["DEFAULT"]
    )

    texts = client.detect_text(
        Image={"Bytes": clean_bytes}
    )

    try:
        labels_response = client.detect_labels(
            Image={"Bytes": clean_bytes},
            MaxLabels=30,
            MinConfidence=55,
        )
    except (AttributeError, TypeError):
        labels_response = {}
    labels = [
        {"name": item.get("Name"), "confidence": item.get("Confidence")}
        for item in labels_response.get("Labels", [])
        if isinstance(item, dict)
    ] if isinstance(labels_response, dict) else []

    face_count = 0
    text_count = 0

    for face in faces.get("FaceDetails", []):
        redact_region(image, face["BoundingBox"])
        face_count += 1

    for detection in texts.get("TextDetections", []):
        if detection.get("Type") == "LINE":
            box = detection["Geometry"]["BoundingBox"]
            redact_region(image, box)
            text_count += 1

    output = BytesIO()
    image.save(output, format="JPEG", quality=90)

    return {
        "image_bytes": output.getvalue(),
        "faces_redacted": face_count,
        "text_regions_redacted": text_count,
        "labels": labels,
        "relevance": relevance_from_labels(labels),
        "privacy_status": "review",
        "public_safe": False,
        "requires_review": True
    }


def relevance_from_labels(labels):
    relevant = {
        "smoke", "smog", "fog", "mist", "haze", "dust", "fire", "flame",
        "air pollution", "pollution", "factory", "industrial", "construction",
        "outdoor", "sky", "weather", "atmosphere",
    }
    irrelevant = {
        "person", "selfie", "document", "text", "screenshot", "computer",
        "indoor", "furniture",
    }
    names = {str(item.get("name", "")).lower() for item in labels}
    matched_relevant = sorted(names & relevant)
    matched_irrelevant = sorted(names & irrelevant)
    if matched_relevant:
        return {"status": "potentially_relevant", "matched_labels": matched_relevant}
    if matched_irrelevant and not (names & {"outdoor", "sky", "weather", "atmosphere"}):
        return {"status": "likely_irrelevant", "matched_labels": matched_irrelevant}
    if names:
        return {"status": "inconclusive", "matched_labels": []}
    return {"status": "relevance_analysis_unavailable", "matched_labels": []}
