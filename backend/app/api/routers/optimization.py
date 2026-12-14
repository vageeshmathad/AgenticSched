"""Typed FastAPI router for Phase 7 Mathematical Optimization Engine."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.optimization.service import (
    execute_optimization_run,
    get_optimization_overview,
    get_optimization_readiness,
    get_optimization_run,
    list_optimization_runs,
)
from app.schemas.common import DataProvenance, ModuleStatusResponse
from app.schemas.optimization import (
    BaselineComparisonItem,
    OptimizationOverviewOut,
    OptimizationReadinessOut,
    OptimizationRunDetailOut,
    OptimizationRunRequest,
    OptimizationSolutionOut,
)

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/optimization", tags=["Mathematical Optimization"])


@router.get("/status", response_model=ModuleStatusResponse)
def get_optimization_status(db: DbSession) -> ModuleStatusResponse:
    readiness = get_optimization_readiness(db)
    runs = list_optimization_runs(db, limit=1)
    return ModuleStatusResponse(
        module="optimization",
        title="Mathematical Optimization Engine",
        target_phase=7,
        status="active",
        data_provenance=readiness.data_provenance
        if readiness.worker_nodes_available > 0
        else DataProvenance.UNAVAILABLE,
        message=(
            f"Phase 7 Multi-Objective Optimizer active (pymoo NSGA-II + HiGHS MILP + Greedy; "
            f"{readiness.worker_nodes_available} schedulable workers, {len(runs)} recent run)."
        ),
        planned_capabilities=[
            "5-objective Pareto optimization (J_SLA, J_intf, J_bal, J_cost, J_mig)",
            "Hard capacity, headroom, dependency, replica, and migration constraints",
            "Comparison across Current K8s, Greedy, HiGHS MILP, and pymoo NSGA-II",
        ],
        items=[],
    )


@router.get("/readiness", response_model=OptimizationReadinessOut)
def optimization_readiness(db: DbSession) -> OptimizationReadinessOut:
    return get_optimization_readiness(db)


@router.get("/overview", response_model=OptimizationOverviewOut)
def optimization_overview(db: DbSession) -> OptimizationOverviewOut:
    return get_optimization_overview(db)


@router.post("/run", response_model=OptimizationRunDetailOut)
def trigger_optimization_run(
    payload: OptimizationRunRequest,
    db: DbSession,
) -> OptimizationRunDetailOut:
    return execute_optimization_run(db, payload)


@router.get("/history", response_model=list[OptimizationRunDetailOut])
def optimization_history(
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[OptimizationRunDetailOut]:
    return list_optimization_runs(db, limit=limit)


@router.get("/runs/{run_id}", response_model=OptimizationRunDetailOut)
def optimization_run_detail(run_id: str, db: DbSession) -> OptimizationRunDetailOut:
    return get_optimization_run(db, run_id)


@router.get("/runs/{run_id}/pareto", response_model=list[OptimizationSolutionOut])
def optimization_run_pareto(run_id: str, db: DbSession) -> list[OptimizationSolutionOut]:
    return get_optimization_run(db, run_id).pareto_solutions


@router.get("/runs/{run_id}/recommendation", response_model=OptimizationSolutionOut | None)
def optimization_run_recommendation(
    run_id: str, db: DbSession
) -> OptimizationSolutionOut | None:
    return get_optimization_run(db, run_id).selected_recommendation


@router.get("/runs/{run_id}/comparison", response_model=list[BaselineComparisonItem])
def optimization_run_comparison(
    run_id: str, db: DbSession
) -> list[BaselineComparisonItem]:
    return get_optimization_run(db, run_id).baseline_comparisons
