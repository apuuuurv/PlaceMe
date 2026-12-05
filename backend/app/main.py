"""FastAPI application factory and lifecycle management."""

import logging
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
from app.modules.identity.router import auth_router, tenants_router
from app.modules.students.router import router as students_router

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the PlaceME FastAPI application."""
    resolved_settings = settings or get_settings()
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
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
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
