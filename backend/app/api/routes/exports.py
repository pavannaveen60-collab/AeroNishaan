from fastapi import APIRouter, Header, HTTPException, Request, status, Query
from ..dependencies import owner_id


router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/{export_id}")
async def get_export(
    export_id: str,
    request: Request,
    x_owner_id: str | None = Header(None, alias="x-owner-id"),
    status_filter: str | None = Query(None, alias="status"),
    category: str | None = None,
    min_latitude: float | None = None,
    max_latitude: float | None = None,
    min_longitude: float | None = None,
    max_longitude: float | None = None,
) -> dict:
    x_owner_id = owner_id(request)
    raise HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "id": export_id,
            "owner_id": x_owner_id,
            "status": "unavailable",
            "message": "Export module is not wired",
            "seeded": False,
            "timestamp": None,
            "filters": {
                "status": status_filter,
                "category": category,
                "min_latitude": min_latitude,
                "max_latitude": max_latitude,
                "min_longitude": min_longitude,
                "max_longitude": max_longitude,
            },
        },
    )
