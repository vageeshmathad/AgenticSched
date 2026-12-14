"""Workload Management API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import DataProvenance, ModuleStatusResponse
from app.schemas.workload import (
    WorkloadOverviewResponse,
    WorkloadRunOut,
    WorkloadScenarioInfo,
    WorkloadStartRequest,
)
from app.services.workload_service import (
    get_workload_overview,
    get_workload_run,
    list_scenarios,
    start_workload,
    stop_workload,
)

router = APIRouter(prefix="/workloads", tags=["Workloads"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("/status", response_model=ModuleStatusResponse, summary="Workload module status")
def get_workloads_status() -> ModuleStatusResponse:
    return ModuleStatusResponse(
        module="workloads",
        title="Workload Generator",
        target_phase=3,
        status="active",
        data_provenance=DataProvenance.SYNTHETIC,
        message="Locust multi-scenario workload generator active (Phase 3).",
        planned_capabilities=[
            "Steady, flash-sale, burst, noisy-neighbour & drift scenarios",
            "User-flow mix (Login, Browse, Search, Cart, Checkout, Order Tracking)",
            "CPU, Memory, I/O, and Network background stress jobs",
        ],
        items=[],
    )


@router.get("/overview", response_model=WorkloadOverviewResponse)
def read_workload_overview(
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> WorkloadOverviewResponse:
    return get_workload_overview(db, limit=limit)


@router.get("/scenarios", response_model=list[WorkloadScenarioInfo])
def read_scenarios() -> list[WorkloadScenarioInfo]:
    return list_scenarios()


@router.post("/start", response_model=WorkloadRunOut)
def trigger_workload_start(payload: WorkloadStartRequest, db: DbSession) -> WorkloadRunOut:
    return start_workload(db, payload)


@router.post("/{run_id}/stop", response_model=WorkloadRunOut)
def trigger_workload_stop(run_id: str, db: DbSession) -> WorkloadRunOut:
    return stop_workload(db, run_id)


@router.get("/runs/{run_id}", response_model=WorkloadRunOut)
def read_workload_run(run_id: str, db: DbSession) -> WorkloadRunOut:
    return get_workload_run(db, run_id)
