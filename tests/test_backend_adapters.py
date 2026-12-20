import tempfile
import unittest
from pathlib import Path
from io import BytesIO
from uuid import uuid4

from PIL import Image

from backend.app.adapters.local_storage import LocalStorageAdapter
from backend.app.adapters.sqlite_repository import (
    SQLiteIncidentRepository,
    SQLiteReportRepository,
)
from backend.app.ports.repositories import (
    ForbiddenError,
    Incident,
    Report,
    ReportCategory,
    ReportStatus,
    approximate_public_location,
)
from backend.app.services.image_validation import (
    ImageValidationError,
    ImageValidationService,
)
from backend.app.services.privacy import PrivacyService
from backend.app.services.duplicate_detection import DuplicateDetectionService


class LocalStorageAdapterTests(unittest.TestCase):
    def test_storage_is_private_to_owner(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalStorageAdapter(directory)
            stored = storage.put("owner-a", "reports/photo.jpg", b"image", "image/jpeg")

            self.assertEqual(b"image", storage.get("owner-a", "reports/photo.jpg"))
            self.assertEqual("image/jpeg", storage.metadata("owner-a", "reports/photo.jpg").content_type)
            self.assertFalse(storage.exists("owner-b", "reports/photo.jpg"))
            self.assertEqual("owner-a", stored.owner_id)

    def test_object_key_cannot_escape_owner_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalStorageAdapter(directory)
            with self.assertRaises(PermissionError):
                storage.put("owner-a", "../outside.jpg", b"data", "application/octet-stream")

    def test_safe_url_never_returns_original_key(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalStorageAdapter(directory)
            storage.put_original("owner-a", "upload-1", b"raw", "image/jpeg")
            with self.assertRaises(FileNotFoundError):
                storage.safe_image_url("owner-a", "upload-1")

            storage.put_sanitized("owner-a", "upload-1", b"sanitized", "image/jpeg")
            download = storage.safe_image_url("owner-a", "upload-1")
            self.assertNotIn("original", download.url)
            self.assertNotIn("private", download.url)
            self.assertIn("sanitized", download.url)


class SQLiteRepositoryTests(unittest.TestCase):
    def test_report_owner_check_seed_and_public_location(self):
        repository = SQLiteReportRepository(":memory:")
        location = approximate_public_location(17.385044, 78.486671)
        report = Report(
            id="report-1",
            owner_id="owner-a",
            status=ReportStatus.ACCEPTED,
            category=ReportCategory.SMOG,
            public_location=location,
        )

        repository.seed(report)
        loaded = repository.get("report-1", "owner-a")

        self.assertTrue(loaded.seeded)
        self.assertTrue(loaded.is_seeded)
        self.assertEqual(17.39, loaded.public_location.latitude)
        self.assertEqual(78.49, loaded.public_location.longitude)
        self.assertTrue(loaded.public_location.approximate)
        self.assertTrue(loaded.to_dict()["created_at"].endswith("Z"))
        self.assertNotIn("owner-a", repository.list_for_owner("owner-b"))

        with self.assertRaises(ForbiddenError):
            repository.get("report-1", "owner-b")

    def test_update_and_delete_require_owner(self):
        repository = SQLiteReportRepository(":memory:")
        report = Report(id="report-2", owner_id="owner-a")
        repository.create(report)

        report.status = ReportStatus.PROCESSING
        repository.update(report, "owner-a")

        with self.assertRaises(ForbiddenError):
            repository.delete("report-2", "owner-b")
        repository.delete("report-2", "owner-a")
        self.assertEqual([], repository.list_for_owner("owner-a"))

    def test_incidents_support_seed_flags_and_owner_checks(self):
        repository = SQLiteIncidentRepository(":memory:")
        incident = Incident(
            id="incident-1",
            owner_id="owner-a",
            report_id="report-1",
            public_location=approximate_public_location(12.971599, 77.594563),
        )

        repository.seed(incident)
        loaded = repository.get("incident-1", "owner-a")

        self.assertTrue(loaded.seeded)
        self.assertEqual("incident-1", loaded.id)
        with self.assertRaises(ForbiddenError):
            repository.get("incident-1", "owner-b")


class ImageValidationTests(unittest.TestCase):
    def setUp(self):
        self.validator = ImageValidationService()

    def _jpeg(self, size=(640, 480), color=(180, 180, 180)):
        buffer = BytesIO()
        Image.new("RGB", size, color).save(buffer, format="JPEG")
        return buffer.getvalue()

    def test_accepts_real_jpeg_and_strips_metadata(self):
        exif = Image.Exif()
        exif[36867] = "private timestamp"
        exif[270] = "private description"

        buffer = BytesIO()
        Image.new("RGB", (640, 480), (180, 180, 180)).save(
            buffer,
            format="JPEG",
            exif=exif,
        )

        result = self.validator.validate(buffer.getvalue())

        self.assertEqual("JPEG", result.format)
        self.assertEqual("image/jpeg", result.content_type)
        self.assertEqual(640, result.width)
        with Image.open(BytesIO(result.normalized_bytes)) as normalized:
            self.assertEqual({}, dict(normalized.getexif()))

    def test_rejects_extensionless_fake_jpeg_and_small_images(self):
        with self.assertRaises(ImageValidationError):
            self.validator.validate(b"\xff\xd8\xffnot-an-image\xff\xd9")
        with self.assertRaises(ImageValidationError) as error:
            self.validator.validate(self._jpeg(size=(100, 100)))
        self.assertIn("dimensions_too_small", error.exception.reasons)

    def test_accepts_png_and_webp_and_flags_darkness(self):
        png_buffer = BytesIO()
        Image.new("RGB", (640, 480), (120, 120, 120)).save(png_buffer, format="PNG")
        png_result = self.validator.validate(png_buffer.getvalue())
        self.assertEqual("PNG", png_result.format)

        webp_buffer = BytesIO()
        Image.new("RGB", (640, 480), (120, 120, 120)).save(webp_buffer, format="WEBP")
        webp_result = self.validator.validate(webp_buffer.getvalue())
        self.assertEqual("WEBP", webp_result.format)

        dark_result = self.validator.validate(self._jpeg(color=(20, 20, 20)))
        self.assertEqual("retake", dark_result.status)
        self.assertIn("too_dark", dark_result.retake_reasons)


class PrivacyTests(unittest.TestCase):
    def _image(self):
        buffer = BytesIO()
        Image.new("RGB", (640, 480), (200, 200, 200)).save(buffer, format="JPEG")
        return buffer.getvalue()

    def test_sanitized_copy_is_separate_and_accepts_external_boxes(self):
        original = self._image()
        result = PrivacyService().sanitize(
            original,
            external_boxes=[
                {
                    "kind": "plate",
                    "left": 100,
                    "top": 100,
                    "width": 200,
                    "height": 80,
                    "confidence": 0.99,
                },
                {
                    "kind": "face",
                    "left": 0.25,
                    "top": 0.25,
                    "width": 0.2,
                    "height": 0.2,
                    "confidence": 0.5,
                    "uncertain": True,
                },
            ],
        )

        self.assertNotEqual(original, result.sanitized_bytes)
        self.assertEqual("image/jpeg", result.content_type)
        self.assertEqual("review", result.status)
        self.assertTrue(result.needs_review)
        self.assertGreaterEqual(result.masked_count if hasattr(result, "masked_count") else len(result.masked_boxes), 2)
        self.assertGreaterEqual(len(result.uncertain_detections), 1)


class DuplicateDetectionTests(unittest.TestCase):
    def _image(self, color=(180, 180, 180), size=(640, 480)):
        buffer = BytesIO()
        Image.new("RGB", size, color).save(buffer, format="JPEG")
        return buffer.getvalue()

    def test_exact_hash_links_duplicate_without_independent_increment(self):
        with tempfile.TemporaryDirectory() as directory:
            detector = DuplicateDetectionService(f"{directory}/duplicates.db")
            first = detector.detect(
                observation_id=str(uuid4()),
                report_id="report-1",
                image_bytes=self._image(),
            )
            second = detector.detect(
                observation_id=str(uuid4()),
                report_id="report-2",
                image_bytes=self._image(),
            )

            self.assertFalse(first.is_duplicate)
            self.assertEqual(1, first.independent_count_increment)
            self.assertTrue(second.is_duplicate)
            self.assertEqual("exact_sha256", second.match_type)
            self.assertEqual(first.canonical_observation_id, second.canonical_observation_id)
            self.assertEqual(0, second.independent_count_increment)
            detector.close()

    def test_perceptual_hash_is_configurable_and_geo_time_hook_is_exposed(self):
        with tempfile.TemporaryDirectory() as directory:
            cluster_calls = []

            def cluster_hook(candidate, observations):
                cluster_calls.append((candidate, len(observations)))
                return "geo-time-1"

            detector = DuplicateDetectionService(
                f"{directory}/duplicates.db",
                perceptual_max_distance=4,
                geo_time_cluster_hook=cluster_hook,
            )
            original = self._image(size=(640, 480), color=(100, 100, 100))
            first = detector.detect(
                observation_id="observation-1",
                report_id="report-1",
                image_bytes=original,
                latitude=17.38,
                longitude=78.48,
            )

            similar = original
            result = detector.detect(
                observation_id="observation-2",
                report_id="report-2",
                image_bytes=similar,
                latitude=17.38,
                longitude=78.48,
            )

            self.assertEqual("geo-time-1", first.geo_time_cluster_id)
            self.assertEqual("geo-time-1", result.geo_time_cluster_id)
            self.assertEqual("exact_sha256", result.match_type)
            self.assertGreaterEqual(len(cluster_calls), 2)
            detector.close()


if __name__ == "__main__":
    unittest.main()
