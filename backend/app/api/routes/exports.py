from uuid import UUID
import json
from ...ports.repositories import NotFoundError, ForbiddenError
from fastapi import APIRouter, HTTPException, Request, Response
from ..dependencies import owner_id

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/{export_id}")
async def get_export(export_id: str, request: Request):
    owner = owner_id(request)
    try:
        UUID(export_id)
        meta = json.loads(request.app.state.storage.get(owner, f"exports/{export_id}.json"))
        request.app.state.report_repository.get(meta["report_id"], owner)
        data = request.app.state.storage.get(owner, f"exports/{export_id}.pdf")
    except (ValueError, FileNotFoundError, NotFoundError, ForbiddenError):
        raise HTTPException(404, "Export not found")
    return Response(data, media_type="application/pdf", headers={"Cache-Control": "no-store"})
