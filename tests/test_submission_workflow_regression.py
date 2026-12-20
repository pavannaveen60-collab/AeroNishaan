from pathlib import Path


PAGE = (
    Path(__file__).parents[1]
    / "frontend"
    / "dashboard-app"
    / "src"
    / "app"
    / "page.tsx"
).read_text()


def test_success_path_closes_and_resets_without_losing_saved_confirmation():
    success_start = PAGE.index("setSubmissionResult(result)")
    success_section = PAGE[success_start:PAGE.index(".catch(", success_start)]
    assert "setSubmitOpen(false)" in success_section
    assert "resetObservation(true)" in success_section
    assert "setSavedToast" in success_section


def test_submission_modal_has_persistent_result_view():
    assert "submissionResult ? <div className=\"submission-result\"" in PAGE
    assert "View on map" in PAGE
    assert "View evidence report" in PAGE


def test_success_refreshes_and_focuses_new_incident():
    assert "setRefresh(n => n + 1)" in PAGE
    assert "setPendingFocusIncidentId(result.incidentId)" in PAGE
    assert "pendingFocusIncidentId && result.incidents.some" in PAGE


def test_submission_controls_are_not_native_form_submits():
    assert "<form" not in PAGE
    assert 'type="submit"' not in PAGE
