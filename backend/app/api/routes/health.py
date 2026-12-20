from datetime import datetime, timezone

from fastapi import APIRouter

from ...schemas import SnakeCaseModel, UtcTimestamp


router = APIRouter(tags=["health"])


class HealthResponse(SnakeCaseModel):
    status: str
    timestamp: UtcTimestamp
    seeded: bool = False


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        timestamp=datetime.now(timezone.utc),
    )
