"""Typed FastAPI router for Phase 11 Adaptive Orchestration & Evaluation."""

import csv
import io
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.core.auth import (
    ALLOWED_REVIEW_ROLES,
    AuthenticatedActor,
    require_reviewer_actor,
    verify_actor_jwt,
)
from app.core.database import get_db
from app.core.exceptions import AppError
from app.orchestration.experiments import run_orchestration_experiment
from app.orchestration.loop import (
    evaluate_cycle_post_execution,
    get_orchestration_overview,
    get_orchestration_policy,
    run_closed_loop_cycle,
    update_orchestration_policy,
)
from app.schemas.common import ModuleStatusResponse
from app.schemas.orchestration import (
    OrchestrationBenchmarkMetricOut,
    OrchestrationCycleOut,
    OrchestrationCycleRunIn,
    OrchestrationExperimentOut,
    OrchestrationExperimentRunIn,
    OrchestrationOverviewOut,
    OrchestrationPolicyConfigOut,
)

DbSession = Annotated[Session, Depends(get_db)]
OperatorActor = Annotated[AuthenticatedActor, Depends(require_reviewer_actor)]

router = APIRouter(tags=["Adaptive Orchestration & Evaluation"])


@router.get("/orchestration/status", response_model=ModuleStatusResponse)
@router.get("/experiments/status", response_model=ModuleStatusResponse)
@router.get("/evaluation/status", response_model=ModuleStatusResponse)
def get_orchestration_module_status(db: DbSession) -> ModuleStatusResponse:
    ov = get_orchestration_overview(db)
    return ModuleStatusResponse(
        module="orchestration",
        title="Adaptive Scheduling Orchestration & Evaluation",
        target_phase=11,
        status="active",
        data_provenance=ov.provenance,
        message=(
            f"Closed-loop orchestration active (mode={ov.policy.control_mode}, "
            f"completed_cycles={ov.completed_cycles})."
        ),
        planned_capabilities=[
            "15-stage closed-loop control (Observe -> Execute -> Verify -> Learn)",
            "Cooldown, hysteresis & hourly action-budget stability guards",
            "4-strategy x 5-scenario statistical evaluation & CSV/JSON export",
        ],
        items=[],
    )


@router.get("/orchestration/overview", response_model=OrchestrationOverviewOut)
def orchestration_overview(db: DbSession) -> OrchestrationOverviewOut:
    return get_orchestration_overview(db)


@router.get("/orchestration/policies", response_model=OrchestrationPolicyConfigOut)
def read_orchestration_policy(db: DbSession) -> OrchestrationPolicyConfigOut:
    return get_orchestration_policy(db)


@router.put("/orchestration/policies", response_model=OrchestrationPolicyConfigOut)
def write_orchestration_policy(
    payload: OrchestrationPolicyConfigOut, db: DbSession, actor: OperatorActor
) -> OrchestrationPolicyConfigOut:
    return update_orchestration_policy(db, payload, actor)


@router.post("/orchestration/cycles/run", response_model=OrchestrationCycleOut)
def trigger_orchestration_cycle(
    payload: OrchestrationCycleRunIn,
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
) -> OrchestrationCycleOut:
    policy = get_orchestration_policy(db)
    actor: AuthenticatedActor | None = None
    if policy.control_mode == "human_approved_execution":
        if not authorization or not authorization.startswith("Bearer "):
            raise AppError(
                "Missing or invalid Authorization Bearer token for human_approved_execution.",
                code="unauthorized",
                status_code=401,
            )
        actor = verify_actor_jwt(authorization.removeprefix("Bearer ").strip())
        if actor.role not in ALLOWED_REVIEW_ROLES:
            raise AppError(
                f"Authenticated role '{actor.role}' cannot trigger execution-capable cycles.",
                code="forbidden",
                status_code=403,
            )
    return run_closed_loop_cycle(db, payload, actor=actor)


@router.post(
    "/orchestration/cycles/{cycle_id}/evaluate/{run_id}",
    response_model=OrchestrationCycleOut,
)
def evaluate_cycle(
    cycle_id: str, run_id: str, db: DbSession
) -> OrchestrationCycleOut:
    return evaluate_cycle_post_execution(db, cycle_id, run_id)


@router.get("/orchestration/cycles", response_model=list[OrchestrationCycleOut])
def list_cycles(db: DbSession) -> list[OrchestrationCycleOut]:
    return get_orchestration_overview(db).cycles


@router.post("/orchestration/experiments/run", response_model=OrchestrationExperimentOut)
def start_orchestration_experiment(
    payload: OrchestrationExperimentRunIn, db: DbSession
) -> OrchestrationExperimentOut:
    return run_orchestration_experiment(db, payload)


@router.get(
    "/orchestration/experiments/compare",
    response_model=list[OrchestrationBenchmarkMetricOut],
)
def compare_orchestration_strategies(db: DbSession) -> list[OrchestrationBenchmarkMetricOut]:
    return get_orchestration_overview(db).latest_comparison


@router.get("/orchestration/experiments/export.csv")
def export_experiments_csv(db: DbSession) -> Response:
    rows = get_orchestration_overview(db).latest_comparison
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "experiment_id",
            "scenario",
            "strategy",
            "sample_count",
            "checkout_success_mean",
            "checkout_success_std",
            "p95_latency_mean_ms",
            "p95_latency_std_ms",
            "jains_fairness_mean",
            "starvation_incidents_mean",
            "stability_score",
            "rollback_count",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.experiment_id,
                r.scenario,
                r.strategy,
                r.sample_count,
                r.checkout_success_mean,
                r.checkout_success_std,
                r.p95_latency_mean_ms,
                r.p95_latency_std_ms,
                r.jains_fairness_mean,
                r.starvation_incidents_mean,
                r.stability_score,
                r.rollback_count,
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=phase11_orchestration_results.csv"},
    )
