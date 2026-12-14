"""Typed FastAPI router for Phase 9 Request-Level Scheduling Engine."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.scheduling.queue_manager import queue_manager
from app.scheduling.service import (
    cancel_scheduled_request,
    get_policy_config,
    get_request_detail,
    get_scheduling_overview,
    run_scheduling_experiment,
    submit_and_schedule_request,
    update_policy_config,
)
from app.schemas.common import ModuleStatusResponse
from app.schemas.scheduling import (
    QueueOverviewOut,
    RequestSubmitIn,
    SchedulingDecisionOut,
    SchedulingExperimentOut,
    SchedulingExperimentRunIn,
    SchedulingMetricOut,
    SchedulingOverviewOut,
    SchedulingPolicyConfigOut,
    SchedulingRequestOut,
    TraceSpanOut,
)

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/scheduling", tags=["Request-Level Scheduling"])


@router.get("/status", response_model=ModuleStatusResponse)
def get_scheduling_module_status(db: DbSession) -> ModuleStatusResponse:
    ov = get_scheduling_overview(db)
    return ModuleStatusResponse(
        module="scheduling",
        title="Request-Level Scheduling",
        target_phase=9,
        status="active",
        data_provenance=ov.provenance,
        message=(
            f"Phase 9 Request-Level Scheduling active (policy={ov.active_policy.active_policy}, "
            f"queue_backend={ov.queue.queue_backend})."
        ),
        planned_capabilities=[
            "Trusted server-side classification across 6 request classes",
            "FIFO, Strict Priority, WFQ, EDF, and Adaptive Priority policies",
            "Bounded queue admission control, checkout protection & Jain's fairness tracking",
        ],
        items=[],
    )


@router.get("/overview", response_model=SchedulingOverviewOut)
def scheduling_overview(db: DbSession) -> SchedulingOverviewOut:
    return get_scheduling_overview(db)


@router.get("/policies", response_model=SchedulingPolicyConfigOut)
def read_scheduling_policies(db: DbSession) -> SchedulingPolicyConfigOut:
    return get_policy_config(db)


@router.put("/policies", response_model=SchedulingPolicyConfigOut)
def write_scheduling_policies(
    payload: SchedulingPolicyConfigOut, db: DbSession
) -> SchedulingPolicyConfigOut:
    return update_policy_config(db, payload)


@router.get("/queue", response_model=QueueOverviewOut)
def read_queue_overview(db: DbSession) -> QueueOverviewOut:
    return queue_manager.snapshot(get_policy_config(db))


@router.post("/requests/submit", response_model=SchedulingRequestOut)
def submit_request(
    payload: RequestSubmitIn,
    db: DbSession,
    x_priority: Annotated[str | None, Header()] = None,
    x_request_class: Annotated[str | None, Header()] = None,
) -> SchedulingRequestOut:
    return submit_and_schedule_request(
        db,
        payload,
        header_priority=x_priority,
        header_class=x_request_class,
    )


@router.get("/requests/{request_id}", response_model=SchedulingRequestOut)
def read_scheduled_request(request_id: str, db: DbSession) -> SchedulingRequestOut:
    return get_request_detail(db, request_id)


@router.post("/requests/{request_id}/cancel", response_model=SchedulingRequestOut)
def cancel_request_endpoint(request_id: str, db: DbSession) -> SchedulingRequestOut:
    return cancel_scheduled_request(db, request_id)


@router.get("/requests/{request_id}/trace", response_model=list[TraceSpanOut])
def read_request_trace(request_id: str, db: DbSession) -> list[TraceSpanOut]:
    return get_request_detail(db, request_id).trace


@router.get("/decisions", response_model=list[SchedulingDecisionOut])
def read_scheduling_decisions(db: DbSession) -> list[SchedulingDecisionOut]:
    return get_scheduling_overview(db).recent_decisions


@router.post("/experiments/run", response_model=SchedulingExperimentOut)
def trigger_scheduling_experiment(
    payload: SchedulingExperimentRunIn, db: DbSession
) -> SchedulingExperimentOut:
    return run_scheduling_experiment(db, payload)


@router.get("/experiments", response_model=list[SchedulingExperimentOut])
def list_scheduling_experiments(db: DbSession) -> list[SchedulingExperimentOut]:
    return get_scheduling_overview(db).experiments


@router.get("/experiments/compare", response_model=list[SchedulingMetricOut])
def compare_scheduling_policies(db: DbSession) -> list[SchedulingMetricOut]:
    return get_scheduling_overview(db).latest_comparison


@router.get("/fairness", response_model=list[SchedulingMetricOut])
def fairness_analysis(db: DbSession) -> list[SchedulingMetricOut]:
    return get_scheduling_overview(db).latest_comparison
