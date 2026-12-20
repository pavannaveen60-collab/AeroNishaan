import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from io import BytesIO

from backend.app.main import create_app


class BackendRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.app = create_app(
            database=f"{self.temp_directory.name}/aeronishaan.db",
            storage_root=f"{self.temp_directory.name}/storage",
        )
        self.client = TestClient(self.app)
        self.headers = {"x-owner-id": "owner-a"}

    def tearDown(self):
        self.app.state.report_repository.close()
        self.app.state.incident_repository.close()
        self.app.state.duplicate_detection.close()
        self.temp_directory.cleanup()

    def test_environment_and_health(self):
        health = self.client.get("/api/v1/health")
        environment = self.client.get("/api/v1/environment")

        self.assertEqual(200, health.status_code)
        self.assertEqual("ok", health.json()["status"])
        self.assertEqual("unavailable", environment.json()["vision"])
        self.assertTrue(environment.json()["simulated"])
        self.assertTrue(environment.json()["timestamp"].endswith("Z"))

    def test_upload_report_get_delete_flow(self):
        image_buffer = BytesIO()
        Image.new("RGB", (640, 480), (180, 180, 180)).save(
            image_buffer,
            format="JPEG",
        )
        created = self.client.post(
            "/api/v1/uploads",
            headers=self.headers,
            json={"content_type": "image/jpeg"},
        )
        self.assertEqual(201, created.status_code)
        upload = created.json()

        content = self.client.put(
            f"/api/v1/uploads/{upload['id']}/content",
            headers={**self.headers, "content-type": "image/jpeg"},
            content=image_buffer.getvalue(),
        )
        self.assertEqual(200, content.status_code)
        self.assertEqual("retake", content.json()["status"])
        self.assertIn("too_blurry", content.json()["image"]["retake_reasons"])

        report = self.client.post(
            "/api/v1/reports",
            headers=self.headers,
            json={
                "upload_id": upload["id"],
                "latitude": 17.385044,
                "longitude": 78.486671,
            },
        )
        self.assertEqual(202, report.status_code)
        report_data = report.json()
        self.assertEqual("retake", report_data["status"])
        self.assertTrue(report_data["public_location"]["approximate"])
        self.assertTrue(report_data["created_at"].endswith("Z"))

        fetched = self.client.get(
            f"/api/v1/reports/{report_data['id']}",
            headers=self.headers,
        )
        self.assertEqual(200, fetched.status_code)
        self.assertIn("processing", fetched.json())
        image = self.client.get(
            f"/api/v1/reports/{report_data['id']}/image",
            headers=self.headers,
        )
        self.assertEqual(200, image.status_code)
        self.assertTrue(image.content)

        deleted = self.client.delete(
            f"/api/v1/reports/{report_data['id']}",
            headers=self.headers,
        )
        self.assertEqual(204, deleted.status_code)
        self.assertEqual(
            404,
            self.client.get(
                f"/api/v1/reports/{report_data['id']}",
                headers=self.headers,
            ).status_code,
        )
        forbidden_delete = self.client.delete(
            f"/api/v1/reports/{report_data['id']}",
            headers={"x-owner-id": "owner-b"},
        )
        self.assertIn(forbidden_delete.status_code, (403, 404))

    def test_owner_isolation_pdf_and_export_states(self):
        report = self.client.post(
            "/api/v1/reports",
            headers=self.headers,
            json={"upload_id": str(uuid4()), "seeded": True},
        ).json()

        forbidden = self.client.get(
            f"/api/v1/reports/{report['id']}",
            headers={"x-owner-id": "owner-b"},
        )
        self.assertEqual(403, forbidden.status_code)

        incidents = self.client.get(
            "/api/v1/incidents",
            headers=self.headers,
        )
        self.assertEqual(200, incidents.status_code)
        self.assertEqual([], incidents.json())

        pdf = self.client.post(
            "/api/v1/incidents/missing/pdf",
            headers=self.headers,
        )
        self.assertEqual(404, pdf.status_code)

        export = self.client.get(
            "/api/v1/exports/export-1",
            headers=self.headers,
        )
        self.assertEqual(404, export.status_code)
        self.assertEqual("NOT_FOUND", export.json()["error"]["code"])


if __name__ == "__main__":
    unittest.main()
