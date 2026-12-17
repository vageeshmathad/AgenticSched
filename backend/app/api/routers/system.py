"""System status, phase readiness, and audit event endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import AuditEventOut, PhaseStatusItem, SystemStatusResponse
from app.services.system_service import get_phase_statuses, get_system_status, list_recent_events

router = APIRouter(prefix="/system", tags=["System"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("/status", response_model=SystemStatusResponse, summary="Control-plane status")
def read_system_status(db: DbSession) -> SystemStatusResponse:
    return get_system_status(db)


@router.get("/phases", response_model=list[PhaseStatusItem], summary="Implementation phase status")
def read_phases() -> list[PhaseStatusItem]:
    return get_phase_statuses()


@router.get("/events", response_model=list[AuditEventOut], summary="Recent audit events")
def read_events(
    db: DbSession,
    limit: int = Query(default=25, ge=1, le=200),
) -> list[AuditEventOut]:
    return list_recent_events(db, limit=limit)
