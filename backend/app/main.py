"""FastAPI application factory and lifecycle management."""

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.database import build_async_engine, build_session_factory
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limit import LoginRateLimiter
from app.modules.identity.router import auth_router, tenants_router
from app.modules.students.router import router as students_router

logger = logging.getLogger(__name__)

# Caller-supplied X-Request-ID values are accepted only in this shape; anything else
# (missing, oversized, odd characters) is replaced with a server-generated UUID.
REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")


def resolve_request_id(raw: str | None) -> str:
    """Return the caller's request ID if well-formed, else a new UUID4."""
    if raw is not None and REQUEST_ID_RE.fullmatch(raw):
        return raw
    return str(uuid.uuid4())


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the PlaceME FastAPI application."""
    resolved_settings = settings or get_settings()
    resolved_settings.validate_for_api()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        engine = build_async_engine(resolved_settings)
        app_instance.state.settings = resolved_settings
        app_instance.state.db_engine = engine
        app_instance.state.session_factory = build_session_factory(engine)
        logger.info(
            "Starting %s backend (env=%s)",
            resolved_settings.app_name,
            resolved_settings.app_env,
        )
        try:
            yield
        finally:
            await engine.dispose()
            logger.info("Disposed database engine cleanly")

    application = FastAPI(
        title=f"{resolved_settings.app_name} API",
        version="0.1.0",
        description="Agentic Placement Intelligence Platform — Modular Monolith API",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.login_rate_limiter = LoginRateLimiter(
        window_seconds=resolved_settings.login_rate_limit_window_seconds,
        max_per_ip=resolved_settings.login_rate_limit_max_per_ip,
        max_per_email=resolved_settings.login_rate_limit_max_per_email,
        max_keys=resolved_settings.login_rate_limit_max_tracked_keys,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        req_id = resolve_request_id(request.headers.get("X-Request-ID"))
        token = request_id_ctx.set(req_id)
        started_at = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.info(
                "HTTP %s %s duration_ms=%s",
                request.method,
                request.url.path,
                duration_ms,
            )
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(tenants_router)
    application.include_router(students_router)

    return application


app = create_app()
