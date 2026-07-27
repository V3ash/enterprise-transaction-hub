from __future__ import annotations

import logging
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from . import __version__
from .api import auth_router, health_router, transaction_router
from .auth import EntraTokenValidator, require_principal
from .config import Settings, get_settings
from .database import Database
from .errors import ApiError
from .schemas import ErrorBody, ErrorDetail, ErrorResponse, RootResponse
from .seed import seed_demo_transactions

LOGGER = logging.getLogger(__name__)
SAFE_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", str(uuid.uuid4()))


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            correlation_id=_correlation_id(request),
            details=details or [],
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(payload),
        headers=headers,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, resolved_settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    database = Database(resolved_settings.database_url)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if resolved_settings.auto_create_schema:
            database.create_schema()
        if resolved_settings.seed_demo_data:
            with database.session_factory.begin() as session:
                seed_demo_transactions(session)
        yield
        database.dispose()

    docs_url = "/docs" if resolved_settings.docs_enabled else None
    app = FastAPI(
        title="Enterprise Transaction Query API",
        summary="Read-optimized transaction search and aggregation",
        description=(
            "A currency-safe query API over the canonical transaction read model produced by "
            "the Azure/Databricks ingestion pipeline."
        ),
        version=__version__,
        docs_url=docs_url,
        redoc_url="/redoc" if resolved_settings.docs_enabled else None,
        openapi_url="/openapi.json" if resolved_settings.docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.database = database
    app.state.token_validator = (
        EntraTokenValidator(resolved_settings)
        if resolved_settings.auth_mode == "entra"
        else None
    )

    if resolved_settings.trusted_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=resolved_settings.trusted_hosts)

    @app.middleware("http")
    async def security_and_correlation_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        supplied = request.headers.get("X-Correlation-ID", "")
        request.state.correlation_id = (
            supplied if SAFE_CORRELATION_ID.fullmatch(supplied) else str(uuid.uuid4())
        )
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cache-Control"] = "no-store"
        if resolved_settings.enable_hsts:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        details = [ErrorDetail.model_validate(detail) for detail in exc.details]
        return _error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                field=".".join(str(part) for part in error["loc"] if part not in {"query", "path"}),
                issue=error["msg"],
            )
            for error in exc.errors()
        ]
        return _error_response(
            request,
            status_code=422,
            code="validation_error",
            message="The request did not pass validation.",
            details=details,
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        message = (
            exc.detail
            if isinstance(exc.detail, str)
            else "The request could not be completed."
        )
        return _error_response(
            request,
            status_code=exc.status_code,
            code="http_error",
            message=message,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        LOGGER.exception(
            "Unhandled request error correlation_id=%s",
            _correlation_id(request),
            exc_info=exc,
        )
        return _error_response(
            request,
            status_code=500,
            code="internal_server_error",
            message="An unexpected error occurred.",
        )

    @app.get("/", response_model=RootResponse, tags=["metadata"])
    def root() -> RootResponse:
        return RootResponse(
            service=resolved_settings.service_name,
            version=__version__,
            documentation=docs_url,
        )

    app.include_router(health_router)
    secured_dependencies = [Depends(require_principal)]
    app.include_router(
        auth_router,
        prefix=resolved_settings.api_prefix,
        dependencies=secured_dependencies,
    )
    app.include_router(
        transaction_router,
        prefix=resolved_settings.api_prefix,
        dependencies=secured_dependencies,
    )
    return app


app = create_app()
