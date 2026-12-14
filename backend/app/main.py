"""FastAPI application entrypoint for AgenticSched."""

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import cluster, health, modules, services, settings, system, workloads
from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.services.system_service import record_audit_event

logger = get_logger("app.main")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize persistence and log startup lifecycle."""
    cfg = get_settings()
    configure_logging(cfg.log_level)
    init_db()
    with SessionLocal() as db:
        record_audit_event(
            db=db,
            event_type="backend_startup",
            source="control_plane",
            severity="info",
            message=f"{cfg.app_name} v{cfg.app_version} started in {cfg.app_env} mode (Phase 1).",
        )
    logger.info("Control plane initialized", extra={"env": cfg.app_env})
    yield
    logger.info("Control plane shutting down")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = get_settings()
    application = FastAPI(
        title=f"{cfg.app_name} Control Plane API",
        version=cfg.app_version,
        description=(
            "Agentic AI-Driven Adaptive Service Chain Scheduling platform control plane."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = str(duration_ms)
        return response

    register_exception_handlers(application)

    prefix = cfg.api_prefix
    application.include_router(health.router, prefix=prefix)
    application.include_router(system.router, prefix=prefix)
    application.include_router(cluster.router, prefix=prefix)
    application.include_router(services.router, prefix=prefix)
    application.include_router(settings.router, prefix=prefix)
    application.include_router(workloads.router, prefix=prefix)
    application.include_router(modules.router, prefix=prefix)

    return application


app = create_app()
