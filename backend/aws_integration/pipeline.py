from .bedrock import analyze_image
from .rekognition import protect_image


def prepare_review_candidate(
    image_bytes,
    report_id,
    storage,
    redactor=protect_image
):

    privacy = redactor(image_bytes)

    stored = storage.upload_review_image(
        privacy["image_bytes"],
        report_id
    )

    return {
        "report_id": report_id,
        "status": "review",
        "review_image_key": stored["key"],
        "faces_redacted": privacy["faces_redacted"],
        "text_regions_redacted":
            privacy["text_regions_redacted"],
        "requires_review": True,
        "public_safe": False
    }


def analyze_reviewed_image(
    image_bytes,
    approved=False,
    analyzer=analyze_image
):

    if not approved:
        raise PermissionError("Privacy approval required")

    analysis = analyzer(image_bytes)

    if (
        analysis.relevance == "irrelevant"
        or analysis.category == "irrelevant"
    ):
        status = "rejected"

    elif analysis.image_quality == "poor":
        status = "retake"

    else:
        status = "review"

    return {
        "status": status,
        "analysis": analysis.model_dump(),
        "requires_corroboration": status == "review",
        "publishable": False
    }