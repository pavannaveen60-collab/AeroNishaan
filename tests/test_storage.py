from unittest.mock import Mock
from uuid import uuid4

import pytest

from backend.aws_integration.storage import S3Storage


def test_original_upload():
    client = Mock()
    storage = S3Storage("test-bucket", client)

    result = storage.upload_original(
        b"simulated image", str(uuid4())
    )

    assert result["key"].startswith("originals/")
    client.put_object.assert_called_once()


def test_pdf_upload():
    storage = S3Storage("test-bucket", Mock())

    result = storage.upload_pdf(
        b"%PDF-1.4 simulated", str(uuid4())
    )

    assert result["key"].endswith(".pdf")


def test_private_original_blocked():
    storage = S3Storage("test-bucket", Mock())

    with pytest.raises(PermissionError):
        storage.generate_download_url(
            "originals/test.jpg",
            authorized=True
        )


def test_unapproved_image_blocked():
    storage = S3Storage("test-bucket", Mock())

    with pytest.raises(PermissionError):
        storage.upload_approved_image(
            b"image", str(uuid4())
        )


def test_unauthorized_download():
    storage = S3Storage("test-bucket", Mock())

    with pytest.raises(PermissionError):
        storage.generate_download_url(
            "reports/test.pdf"
        )


def test_authorized_download():
    client = Mock()

    client.generate_presigned_url.return_value = (
        "https://example.com/simulated-download"
    )

    storage = S3Storage("test-bucket", client)

    result = storage.generate_download_url(
        "reports/test.pdf",
        authorized=True
    )

    assert result.startswith("https://")
    client.generate_presigned_url.assert_called_once()