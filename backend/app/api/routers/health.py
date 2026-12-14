"""Health and readiness endpoints."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import check_db_health, get_db
from app.schemas.common import HealthResponse, ReadinessCheck, ReadinessResponse
from app.services.system_service import get_uptime_seconds

router = APIRouter(prefix="/health", tags=["Health"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=HealthResponse, summary="Liveness check")
def health_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
        uptime_seconds=get_uptime_seconds(),
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Subsystem readiness check")
def readiness_check(db: DbSession) -> ReadinessResponse:
    db_ok, db_err = check_db_health(db)
    checks = [
        ReadinessCheck(
            name="database",
            ready=db_ok,
            detail="SQLAlchemy connection healthy" if db_ok else f"DB error: {db_err}",
        ),
        ReadinessCheck(
            name="api_control_plane",
            ready=True,
            detail="FastAPI router registry active (Phase 1)",
        ),
    ]
    overall = "ready" if all(c.ready for c in checks) else "degraded"
    return ReadinessResponse(
        status=overall,
        timestamp=datetime.now(UTC),
        checks=checks,
    )
