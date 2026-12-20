from pathlib import Path


HELPER = (Path(__file__).parents[1] / "frontend/dashboard-app/src/lib/image-processing.ts").read_text()
PAGE = (Path(__file__).parents[1] / "frontend/dashboard-app/src/app/page.tsx").read_text()


def test_client_compression_limits_are_configured():
    assert "MAX_IMAGE_EDGE = 1920" in HELPER
    assert "MAX_IMAGE_BYTES = 1.5 * 1024 * 1024" in HELPER


def test_camera_and_gallery_use_common_preparation():
    assert "void choosePhoto(file)" in PAGE
    assert "void choosePhoto(event.target.files?.[0])" in PAGE
    assert "prepareImage(file)" in PAGE
