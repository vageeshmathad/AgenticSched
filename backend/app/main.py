"""FastAPI application entrypoint for AgenticSched."""

import asyncio
import contextlib
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routers import (
    agent,
    cluster,
    execution,
    forecasting,
    health,
    interference,
    modules,
    monitoring,
    optimization,
    orchestration,
    scheduling,
    services,
    settings,
    system,
    workloads,
)
from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.monitoring.collector import collect_monitoring_snapshot
from app.services.system_service import record_audit_event

logger = get_logger("app.main")


async def _monitoring_background_loop(stop_event: asyncio.Event) -> None:
    """Periodically persist Prometheus telemetry snapshots for historical continuity."""
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(_collect_once)
        except Exception as exc:
            logger.debug("Periodic monitoring collection skipped", extra={"reason": str(exc)})
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=30.0)


def _collect_once() -> None:
    with SessionLocal() as db:
        collect_monitoring_snapshot(db, window="5m", persist=True)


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
            message=f"{cfg.app_name} v{cfg.app_version} started in {cfg.app_env} mode.",
        )
    stop_event = asyncio.Event()
    bg_task: asyncio.Task[None] | None = None
    if cfg.app_env != "test":
        bg_task = asyncio.create_task(_monitoring_background_loop(stop_event))
    logger.info("Control plane initialized", extra={"env": cfg.app_env})
    yield
    stop_event.set()
    if bg_task is not None:
        bg_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await bg_task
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
    application.include_router(monitoring.router, prefix=prefix)
    application.include_router(interference.router, prefix=prefix)
    application.include_router(forecasting.router, prefix=prefix)
    application.include_router(optimization.router, prefix=prefix)
    application.include_router(agent.router, prefix=prefix)
    application.include_router(scheduling.router, prefix=prefix)
    application.include_router(execution.router, prefix=prefix)
    application.include_router(orchestration.router, prefix=prefix)
    application.include_router(modules.router, prefix=prefix)

    dist_dir = (Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index_file = dist_dir / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (dist_dir / full_path).resolve()
        if full_path and candidate.is_file() and dist_dir in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index_file)

    return application


app = create_app()
