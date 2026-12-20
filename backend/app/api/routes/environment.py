from fastapi import APIRouter, Request

from ...ports.storage import utc_iso, utc_now


router = APIRouter(tags=["environment"])


@router.get("/environment")
async def environment(request: Request) -> dict:
    vision = getattr(request.app.state, "vision", None)
    return {
        "environment": "local",
        "status": "operational",
        "aws": "unavailable",
        "cognito": "unavailable",
        "vision": "operating" if vision is not None else "unavailable",
        "pdf": "unavailable",
        "exports": "unavailable",
        "simulated": True,
        "seeded": False,
        "timestamp": utc_iso(utc_now()),
        "data_sources": ["local_sqlite", "local_storage"],
    }
