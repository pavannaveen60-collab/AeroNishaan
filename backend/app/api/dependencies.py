import os
import re
from functools import lru_cache

import httpx
from fastapi import HTTPException, Request, status

from ..ports.repositories import IncidentRepository, ReportRepository
from ..ports.storage import StoragePort
from ..ports.vision import VisionPort


@lru_cache(maxsize=8)
def _jwks(issuer):
    response = httpx.get(issuer + "/.well-known/jwks.json", timeout=5)
    response.raise_for_status()
    return response.json()


def owner_id(request: Request) -> str:
    if request.app.state.auth_enabled:
        from jose import jwt
        authorization = request.headers.get("authorization", "")
        token = authorization.removeprefix("Bearer ").strip()
        issuer = os.getenv("COGNITO_ISSUER", "")
        client = os.getenv("COGNITO_CLIENT_ID", "")
        if not authorization.startswith("Bearer ") or not issuer.startswith("https://") or not client:
            raise HTTPException(401, "Valid Cognito authentication is required")
        try:
            keys = _jwks(issuer)
            kid = jwt.get_unverified_header(token).get("kid")
            key = next((k for k in keys["keys"] if k["kid"] == kid), None)
            if key is None:
                _jwks.cache_clear()
                key = next(k for k in _jwks(issuer)["keys"] if k["kid"] == kid)
            claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer, audience=client,
                                options={"require_exp": True, "require_sub": True, "require_aud": True, "verify_at_hash": False})
            if claims.get("token_use") != "id":
                raise ValueError("Expected Cognito ID token")
            value = claims["sub"]
        except Exception as exc:
            raise HTTPException(401, "Invalid or expired Cognito ID token") from exc
    else:
        value = request.headers.get("x-owner-id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Valid owner identity required")
    return value


def storage(request: Request) -> StoragePort:
    return request.app.state.storage


def reports(request: Request) -> ReportRepository:
    return request.app.state.report_repository


def incidents(request: Request) -> IncidentRepository:
    return request.app.state.incident_repository


def vision(request: Request) -> VisionPort | None:
    return getattr(request.app.state, "vision", None)
