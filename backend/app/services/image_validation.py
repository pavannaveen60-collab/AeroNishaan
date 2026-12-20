from dataclasses import dataclass
from io import BytesIO
from typing import Iterable

from PIL import Image, ImageOps, UnidentifiedImageError


class ImageValidationError(ValueError):
    def __init__(
        self,
        message: str,
        reasons: Iterable[str] = (),
    ):
        super().__init__(message)
        self.reasons = list(reasons)


@dataclass(frozen=True)
class ImageValidationResult:
    normalized_bytes: bytes
    format: str
    content_type: str
    width: int
    height: int
    status: str
    retake_reasons: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "format": self.format,
            "content_type": self.content_type,
            "width": self.width,
            "height": self.height,
            "status": self.status,
            "retake": self.status == "retake",
            "retake_reasons": list(self.retake_reasons),
        }


class ImageValidationService:
    MAGIC_FORMATS = {
        b"\xff\xd8\xff": "JPEG",
        b"\x89PNG\r\n\x1a\n": "PNG",
        b"RIFF": "WEBP",
    }

    def __init__(
        self,
        max_size_bytes: int = 10 * 1024 * 1024,
        min_width: int = 320,
        min_height: int = 240,
        max_width: int = 8192,
        max_height: int = 8192,
        blur_variance_threshold: float = 8.0,
        darkness_mean_threshold: float = 45.0,
    ):
        self.max_size_bytes = max_size_bytes
        self.min_width = min_width
        self.min_height = min_height
        self.max_width = max_width
        self.max_height = max_height
        self.blur_variance_threshold = blur_variance_threshold
        self.darkness_mean_threshold = darkness_mean_threshold

    def validate(self, content: bytes) -> ImageValidationResult:
        if not content:
            raise ImageValidationError("upload content is required", ["empty"])
        if len(content) > self.max_size_bytes:
            raise ImageValidationError(
                "upload exceeds the maximum allowed size",
                ["file_too_large"],
            )

        actual_format = self._verify_magic_format(content)
        try:
            with Image.open(BytesIO(content)) as source:
                source.verify()
            with Image.open(BytesIO(content)) as source:
                source.load()
                pil_format = source.format
                if pil_format not in {"JPEG", "PNG", "WEBP"}:
                    raise ImageValidationError(
                        "unsupported image format",
                        ["unsupported_format"],
                    )
                if pil_format != actual_format:
                    raise ImageValidationError(
                        "image bytes do not match their declared format",
                        ["format_mismatch"],
                    )

                oriented = ImageOps.exif_transpose(source)
                width, height = oriented.size
                if width < self.min_width or height < self.min_height:
                    raise ImageValidationError(
                        "image dimensions are too small",
                        ["dimensions_too_small"],
                    )
                if width > self.max_width or height > self.max_height:
                    raise ImageValidationError(
                        "image dimensions are too large",
                        ["dimensions_too_large"],
                    )

                normalized = self._strip_metadata(oriented, pil_format)
        except UnidentifiedImageError as exc:
            raise ImageValidationError(
                "content is not an actual JPEG, PNG, or WebP image",
                ["invalid_image"],
            ) from exc
        except (OSError, ValueError) as exc:
            if isinstance(exc, ImageValidationError):
                raise
            raise ImageValidationError(
                "image could not be decoded safely",
                ["invalid_image"],
            ) from exc

        if actual_format == "JPEG":
            content_type = "image/jpeg"
        elif actual_format == "PNG":
            content_type = "image/png"
        else:
            content_type = "image/webp"

        retake_reasons = self._quality_retake_reasons(normalized)
        status = "retake" if retake_reasons else "uploaded"
        return ImageValidationResult(
            normalized_bytes=normalized,
            format=actual_format,
            content_type=content_type,
            width=width,
            height=height,
            status=status,
            retake_reasons=tuple(retake_reasons),
        )

    def _verify_magic_format(self, content: bytes) -> str:
        if content.startswith(b"\xff\xd8\xff"):
            if not content.endswith(b"\xff\xd9"):
                raise ImageValidationError(
                    "JPEG data is incomplete",
                    ["incomplete_jpeg"],
                )
            return "JPEG"
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            return "PNG"
        if len(content) >= 12 and content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            return "WEBP"
        raise ImageValidationError(
            "unsupported or invalid image bytes",
            ["invalid_image"],
        )

    def _strip_metadata(self, image: Image.Image, image_format: str) -> bytes:
        if image_format == "JPEG":
            clean = image.convert("RGB")
            target_format = "JPEG"
            save_kwargs = {"format": target_format, "quality": 90, "optimize": True}
        elif image_format == "PNG":
            clean = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            target_format = "PNG"
            save_kwargs = {"format": target_format, "optimize": True}
        else:
            clean = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            target_format = "WEBP"
            save_kwargs = {"format": target_format, "quality": 90, "method": 6}

        buffer = BytesIO()
        clean.save(buffer, **save_kwargs)
        return buffer.getvalue()

    def _quality_retake_reasons(self, normalized: bytes) -> list[str]:
        reasons: list[str] = []
        try:
            import numpy as np

            with Image.open(BytesIO(normalized)) as image:
                gray_image = image.convert("L")
                gray_image.thumbnail(
                    (640, 640),
                    Image.Resampling.LANCZOS
                )
                gray = np.asarray(
                    gray_image,
                    dtype=np.float64
                )

            center = gray[1:-1, 1:-1]
            laplacian = (
                gray[:-2, 1:-1]
                + gray[2:, 1:-1]
                + gray[1:-1, :-2]
                + gray[1:-1, 2:]
                - 4.0 * center
            )
            laplacian_variance = float(laplacian.var())
            if laplacian_variance < self.blur_variance_threshold:
                reasons.append("too_blurry")

            mean_brightness = float(gray.mean())
            if mean_brightness < self.darkness_mean_threshold:
                reasons.append("too_dark")
            elif mean_brightness > 245:
                reasons.append("too_bright")
        except ImportError:
            reasons.append("quality_check_unavailable")
        except Exception:
            reasons.append("quality_check_unavailable")
        return reasons
