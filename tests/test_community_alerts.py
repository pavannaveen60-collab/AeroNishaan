import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes.community_alerts import router, ALERT_OWNER, distance_km
from backend.app.adapters.sqlite_repository import SQLiteReportRepository, SQLiteIncidentRepository
from backend.app.ports.repositories import Report, ReportCategory, ReportStatus, PublicLocation

class MemoryStorage:
    def __init__(self):
        self.values = {}
    def get(self, owner, key):
        try:
            return self.values[(owner, key)]
        except KeyError:
            raise FileNotFoundError(key)

class CommunityAlertsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        path = Path(self.temp.name) / "test.sqlite3"
        self.app = FastAPI()
        self.app.state.auth_enabled = False
        self.app.state.report_repository = SQLiteReportRepository(path)
        self.app.state.incident_repository = SQLiteIncidentRepository(path)
        self.app.state.storage = MemoryStorage()
        self.app.include_router(router, prefix="/api/v1/reports")
        self.client = TestClient(self.app)
        self.base = "/api/v1/reports/community-alerts"
        self.alice = {"x-owner-id": "alice"}
        self.bob = {"x-owner-id": "bob"}
        self.report = Report(id="r1", owner_id="alice", status=ReportStatus.REVIEW,
            category=ReportCategory.SMOKE, public_location=PublicLocation(22.30, 73.36))
        self.app.state.report_repository.create(self.report)
        self.set_analysis()

    def tearDown(self):
        self.temp.cleanup()

    def set_analysis(self, simulated=False, category="smoke"):
        self.app.state.storage.values[("alice","analysis/r1.json")] = json.dumps({
            "status":"completed", "simulated":simulated, "category":category, "relevance":"relevant"}).encode()

    def nearby(self, headers, lat=22.30, lon=73.36):
        response = self.client.post(self.base+"/nearby", headers=headers,
            json={"latitude":lat,"longitude":lon})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["alerts"]

    def publish(self, headers=None):
        return self.client.post(self.base+"/publish/r1", headers=headers or self.alice)

    def test_opt_in_cross_account_and_no_private_data(self):
        self.assertEqual(self.nearby(self.bob), [])
        self.assertEqual(self.publish(self.bob).status_code, 404)
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(self.nearby(self.alice), [])
        rows = self.nearby(self.bob, 22.31)
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), {"id","category","distance_km","observed_at","expires_at"})
        self.assertNotIn("r1", rows[0]["id"])
        self.assertEqual(rows[0]["category"], "smoke")
        self.assertEqual(self.nearby(self.bob, 22.33), [])
        self.assertEqual(self.app.state.incident_repository.list_for_owner("alice"), [])
        self.assertEqual(self.app.state.incident_repository.list_for_owner("bob"), [])
        self.assertEqual(self.client.post(self.base+"/nearby", headers={"x-owner-id":ALERT_OWNER},
            json={"latitude":22.3,"longitude":73.36}).status_code,401)
        self.assertEqual(self.client.delete(self.base+"/publish/r1",headers=self.alice).status_code,200)
        self.assertEqual(self.nearby(self.bob), [])

    def test_invalid_seeded_simulated_stale_rejected(self):
        self.set_analysis(simulated=True)
        self.assertEqual(self.publish().status_code, 409)
        self.set_analysis()
        self.report.seeded = True
        self.app.state.report_repository.update(self.report, "alice")
        self.assertEqual(self.publish().status_code, 409)
        self.report.seeded = False
        self.report.observed_at = datetime.now(timezone.utc) - timedelta(hours=3)
        self.app.state.report_repository.update(self.report, "alice")
        self.assertEqual(self.publish().status_code, 409)
        self.report.observed_at = datetime.now(timezone.utc)
        self.report.status = ReportStatus.REJECTED
        self.app.state.report_repository.update(self.report, "alice")
        self.assertEqual(self.publish().status_code, 409)

    def test_deleted_report_no_longer_present(self):
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(len(self.nearby(self.bob)), 1)
        self.app.state.report_repository.delete("r1", "alice")
        self.assertEqual(self.nearby(self.bob), [])

    def test_distance_and_validation(self):
        self.assertAlmostEqual(distance_km(22.3,73.36,22.3,73.36),0)
        self.assertGreater(distance_km(22.3,73.36,22.33,73.36),2)
        self.assertEqual(self.client.post(self.base+"/nearby",headers=self.bob,
            json={"latitude":91,"longitude":73}).status_code,422)

if __name__ == "__main__":
    unittest.main()
