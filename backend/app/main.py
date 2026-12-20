import atexit
import json
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .adapters.local_storage import LocalStorageAdapter
from .adapters.sqlite_repository import (
    SQLiteIncidentRepository,
    SQLiteReportRepository,
)
from .api.routes.environment import router as environment_router
from .api.routes.exports import router as exports_router
from .api.routes.incidents import router as incidents_router
from .api.routes.reports import router as reports_router
from .api.routes.uploads import router as uploads_router
from .ports.vision import VisionPort
from .services.duplicate_detection import DuplicateDetectionService
from .api.routes.health import router as health_router
from .config import get_settings
from .schemas import ErrorEnvelope


REDACT_KEYS = {
    "authorization",
    "token",
    "access_token",
    "refresh_token",
    "password",
    "secret",
    "api_key",
    "email",
    "phone",
    "owner_id",
    "latitude",
    "longitude",
}
BEARER_PATTERN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~-]+")
SECRET_PATTERN = re.compile(
    r"(?i)(password|secret|token|api_key)\s*[=:]\s*[^\s,;]+"
)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if str(key).lower() in REDACT_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        value = BEARER_PATTERN.sub("Bearer [REDACTED]", value)
        value = SECRET_PATTERN.sub(r"\1=[REDACTED]", value)
    return value


class StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(StructuredFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def create_app(
    database: str | Path | None = None,
    storage_root: str | Path | None = None,
    vision: VisionPort | None = None,
    auth_enabled: bool | None = None,
) -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    if database is None:
        database = (
            settings.database_url.removeprefix("sqlite:///")
            if settings.database_url.startswith("sqlite:///")
            else settings.database_url
        )
    if storage_root is None:
        storage_root = settings.storage_root
    if auth_enabled is None:
        auth_enabled = settings.auth_enabled
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            yield
        finally:
            application.state.report_repository.close()
            application.state.incident_repository.close()
            application.state.duplicate_detection.close()

    app = FastAPI(
        title="AeroNishaan API",
        version="1",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Owner-ID"],
        expose_headers=["X-Export-ID", "X-Request-ID"],
    )

    app.state.storage = LocalStorageAdapter(storage_root)
    app.state.report_repository = SQLiteReportRepository(database)
    app.state.incident_repository = SQLiteIncidentRepository(database)
    app.state.duplicate_detection = DuplicateDetectionService(database)
    app.state.aws_enabled = os.getenv("AWS_ENABLED", "false").lower() == "true"
    if app.state.aws_enabled:
        if not auth_enabled:
            raise RuntimeError("AWS mode requires Cognito authentication")
        import boto3
        from .adapters.aws import S3Adapter, DynamoRepository, CloudDuplicateDetector
        from .adapters.resilient_vision import ResilientVision
        app.state.report_repository.close()
        app.state.incident_repository.close()
        app.state.duplicate_detection.close()
        dynamo = boto3.resource("dynamodb")
        app.state.storage = S3Adapter(os.environ["S3_BUCKET"], boto3.client("s3"))
        app.state.report_repository = DynamoRepository(dynamo.Table(os.environ["REPORTS_TABLE"]), "report")
        app.state.incident_repository = DynamoRepository(dynamo.Table(os.environ["INCIDENTS_TABLE"]), "incident")
        app.state.duplicate_detection = CloudDuplicateDetector(
            dynamo.Table(os.environ["IMAGE_OBSERVATIONS_TABLE"])
        )
        vision = vision or ResilientVision()
    app.state.vision = vision
    app.state.auth_enabled = auth_enabled

    app.include_router(environment_router, prefix="/api/v1")
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(uploads_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(incidents_router, prefix="/api/v1")
    app.include_router(exports_router, prefix="/api/v1")

    def utc_timestamp() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def error_response(
        request: Request,
        code: str,
        message: str,
        status_code: int,
        details: dict[str, Any] | None = None,
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        envelope = ErrorEnvelope(
            error={
                "code": code,
                "message": message,
                "details": redact(details or {}),
                "timestamp": datetime.now(timezone.utc),
                "request_id": request_id,
            }
        )
        logging.getLogger("aeronishaan").error(
            "%s",
            redact({
                "request_id": request_id,
                "code": code,
                "path": str(request.url.path),
                "status_code": status_code,
            }),
            extra={"request_id": request_id},
        )
        return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        code_map = {
            400: "VALIDATION_ERROR",
            401: "AUTH_REQUIRED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            422: "IMAGE_INVALID",
            503: "INTEGRATION_UNAVAILABLE",
        }
        code = code_map.get(exc.status_code, "REQUEST_FAILED")
        detail = exc.detail
        if isinstance(detail, dict) and "status" in detail:
            status_name = str(detail.get("status", "")).lower()
            if status_name == "unavailable" and "pdf" in str(request.url.path).lower():
                code = "PDF_UNAVAILABLE"
            elif status_name == "unavailable" and "export" in str(request.url.path).lower():
                code = "EXPORT_UNAVAILABLE"
            elif status_name == "unavailable" and "vision" in str(request.url.path).lower():
                code = "VISION_UNAVAILABLE"
        message = detail if isinstance(detail, str) else "Request could not be completed"
        return error_response(request, code, message, exc.status_code, {"detail": detail})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return error_response(
            request,
            "VALIDATION_ERROR",
            "Request validation failed",
            422,
            {"errors": exc.errors(include_input=False)},
        )

    @app.exception_handler(ValidationError)
    async def pydantic_exception_handler(request: Request, exc: ValidationError):
        return error_response(
            request,
            "VALIDATION_ERROR",
            "Response or application validation failed",
            422,
            {"errors": exc.errors(include_input=False)},
        )

    @app.exception_handler(Exception)
    async def internal_exception_handler(request: Request, exc: Exception):
        return error_response(
            request,
            "INTERNAL_ERROR",
            "Internal service error",
            500,
            {},
        )

    return app


app = create_app()
atexit.register(app.state.report_repository.close)
atexit.register(app.state.incident_repository.close)
atexit.register(app.state.duplicate_detection.close)
