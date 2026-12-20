import os
from uuid import UUID, uuid4

import boto3

from .config import AWS_REGION


class S3Storage:

    def __init__(self, bucket=None, client=None):
        self.bucket = bucket or os.getenv("S3_BUCKET_NAME")

        if not self.bucket:
            raise ValueError("S3_BUCKET_NAME is required")

        self.client = client or boto3.client(
            "s3",
            region_name=AWS_REGION
        )

    def _upload(self, data, report_id, prefix, extension, content_type):

        if not data or len(data) > 10 * 1024 * 1024:
            raise ValueError("Invalid file size")

        report_id = str(UUID(str(report_id)))

        key = f"{prefix}/{report_id}/{uuid4()}.{extension}"

        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256"
        )

        return {
            "bucket": self.bucket,
            "key": key,
            "content_type": content_type
        }

    def upload_original(self, data, report_id, image_format="jpeg"):

        if image_format not in ("jpeg", "png"):
            raise ValueError("Unsupported image format")

        extension = "jpg" if image_format == "jpeg" else "png"

        return self._upload(
            data, report_id, "originals",
            extension, f"image/{image_format}"
        )

    def upload_review_image(self, data, report_id):

        return self._upload(
            data, report_id, "review",
            "jpg", "image/jpeg"
        )

    def upload_approved_image(self, data, report_id, approved=False):

        if not approved:
            raise PermissionError("Privacy review required")

        return self._upload(
            data, report_id, "redacted",
            "jpg", "image/jpeg"
        )

    def upload_pdf(self, data, report_id):

        if not isinstance(data, bytes) or not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF")

        return self._upload(
            data, report_id, "reports",
            "pdf", "application/pdf"
        )

    def generate_download_url(self, key, authorized=False, expires=300):

        if not authorized:
            raise PermissionError("Download not authorized")

        if not key.startswith(("redacted/", "reports/")):
            raise PermissionError("Private file cannot be shared")

        if not 1 <= expires <= 900:
            raise ValueError("Invalid expiration")

        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key
            },
            ExpiresIn=expires
        )