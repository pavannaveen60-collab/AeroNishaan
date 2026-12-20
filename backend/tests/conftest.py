import tempfile
import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from backend.app.main import create_app


@pytest_asyncio.fixture
async def api(tmp_path: Path):
    app = create_app(
        database=tmp_path / "aeronishaan.db",
        storage_root=tmp_path / "uploads",
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        yield client
    app.state.report_repository.close()
    app.state.incident_repository.close()
    app.state.duplicate_detection.close()


@pytest.fixture
def owner_headers():
    return {"x-owner-id": "owner-a"}
