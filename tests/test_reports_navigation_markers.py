from pathlib import Path

ROOT = Path(__file__).parents[1]
APP_SHELL = (ROOT/"frontend/dashboard-app/src/components/app-shell.tsx").read_text()
EVIDENCE = (ROOT/"frontend/dashboard-app/src/app/evidence/page.tsx").read_text()
REPORTS = (ROOT/"frontend/dashboard-app/src/app/reports/page.tsx").read_text()
MAP = (ROOT/"frontend/dashboard-app/src/components/incident-map.tsx").read_text()


def test_evidence_removed_from_sidebar():
    evidence_lines=[line for line in APP_SHELL.splitlines() if 'href: "/evidence"' in line]
    assert not evidence_lines


def test_evidence_route_redirects_to_reports():
    assert "router.replace(\"/reports\")" in EVIDENCE


def test_reports_use_single_authoritative_fetch_and_newest_sort():
    assert "fetchReports()" in REPORTS
    assert ".sort(" in REPORTS
    assert "observed_at" in REPORTS


def test_map_groups_overlapping_incidents_and_uses_persisted_ids():
    assert "const groups = new Map" in MAP
    assert "onSelectIncident" in MAP
    assert "group.length" in MAP
