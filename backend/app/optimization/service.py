"""Orchestration, baseline comparison aggregation, and persistence for Phase 7 Optimization."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.optimization import OptimizationRunRecord, OptimizationSolutionRecord
from app.optimization.context import (
    OptimizationProblemContext,
    build_problem_context,
)
from app.optimization.evaluator import (
    check_problem_feasibility,
    eval_to_schema,
)
from app.optimization.solvers import (
    SolverRunOutput,
    select_recommendation,
    solve_current_baseline,
    solve_greedy_baseline,
    solve_milp_reference,
    solve_nsga2,
)
from app.schemas.common import DataProvenance, OptimizerWeights
from app.schemas.optimization import (
    BaselineComparisonItem,
    OptimizationOverviewOut,
    OptimizationReadinessOut,
    OptimizationRunDetailOut,
    OptimizationRunRequest,
    OptimizationSolutionOut,
)
from app.services.settings_service import get_platform_settings

_ASSUMPTIONS: list[str] = [
    "Chain latency aggregates sequential hops plus max(payment, shipping) parallel settlement.",
    (
        "Unmeasured Phase 5 interference cells stay Unavailable (never zero); "
        "resource-aware sigma_i^k estimates fill missing pairs with uncertainty flagged."
    ),
    (
        "Phase 5 Performance-Resource curves supply replica capacity only where "
        "validated model_suitable=True."
    ),
    "Recommendations are proposal-only in Phase 7 and do not alter live Kubernetes Deployments.",
]


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def get_optimization_readiness(db: Session) -> OptimizationReadinessOut:
    ctx = build_problem_context(db, scenario="steady", source="auto")
    avail_workers = sum(1 for n in ctx.nodes if n.ready and n.schedulable)
    suitable_pr = sum(1 for s in ctx.services if s.perf_resource_suitable)

    from app.forecasting.service import get_latest_class_forecasts

    fc_count = len(get_latest_class_forecasts(db))
    warnings = list(ctx.warnings)
    if not ctx.kubernetes_reachable:
        warnings.append(
            "Kubernetes cluster unreachable; run with 'synthetic_experiment' or connect Kind."
        )

    return OptimizationReadinessOut(
        ready=True,
        kubernetes_reachable=ctx.kubernetes_reachable,
        prometheus_reachable=ctx.prometheus_reachable,
        worker_nodes_available=avail_workers,
        services_count=len(ctx.services),
        interference_measured_cells=ctx.interference_measured_cells,
        interference_total_cells=ctx.interference_total_cells,
        forecast_classes_ready=fc_count,
        perf_resource_suitable_count=suitable_pr,
        pymoo_available=True,
        scipy_milp_available=True,
        ortools_available=False,
        ortools_note=(
            "OR-Tools native WinDLL blocked by Windows App Control policy (WinError 4551); "
            "exact reference MILP uses scipy.optimize.milp (HiGHS)."
        ),
        data_provenance=ctx.data_provenance,
        warnings=warnings,
    )


def _aggregate_comparison(
    algo: str,
    runs: list[SolverRunOutput],
    notes: str | None = None,
) -> BaselineComparisonItem:
    feasible_flags = [1.0 if any(ev.feasible for _, ev in r.solutions) else 0.0 for r in runs]
    # Take best/first solution per run for comparison metrics
    evals = [
        min((ev for _, ev in r.solutions), key=lambda e: e.objectives[0])
        for r in runs
        if r.solutions
    ]
    runtimes = [r.runtime_ms for r in runs]
    if not evals:
        return BaselineComparisonItem(
            algorithm=algo,
            feasible_rate=0.0,
            runs_count=len(runs),
            runtime_ms_mean=round(float(np.mean(runtimes)), 2) if runtimes else 0.0,
            runtime_ms_std=round(float(np.std(runtimes)), 2) if len(runtimes) > 1 else 0.0,
            j_sla_mean=0.0,
            j_intf_mean=0.0,
            j_bal_mean=0.0,
            j_cost_mean=0.0,
            j_mig_mean=0.0,
            checkout_latency_ms_mean=0.0,
            sla_violation_rate_mean=1.0,
            total_replicas_mean=0.0,
            total_migrations_mean=0.0,
            notes=notes or "Solver produced no valid candidate solution (infeasible).",
        )

    return BaselineComparisonItem(
        algorithm=algo,
        feasible_rate=round(float(np.mean(feasible_flags)), 4),
        runs_count=len(runs),
        runtime_ms_mean=round(float(np.mean(runtimes)), 2),
        runtime_ms_std=round(float(np.std(runtimes)), 2) if len(runtimes) > 1 else 0.0,
        j_sla_mean=round(float(np.mean([e.objectives[0] for e in evals])), 4),
        j_sla_std=round(float(np.std([e.objectives[0] for e in evals])), 4)
        if len(evals) > 1
        else 0.0,
        j_intf_mean=round(float(np.mean([e.objectives[1] for e in evals])), 4),
        j_bal_mean=round(float(np.mean([e.objectives[2] for e in evals])), 4),
        j_cost_mean=round(float(np.mean([e.objectives[3] for e in evals])), 4),
        j_mig_mean=round(float(np.mean([e.objectives[4] for e in evals])), 4),
        checkout_latency_ms_mean=round(float(np.mean([e.checkout_latency_ms for e in evals])), 2),
        sla_violation_rate_mean=round(float(np.mean([e.sla_violation_rate for e in evals])), 4),
        total_replicas_mean=round(float(np.mean([e.total_replicas for e in evals])), 2),
        total_migrations_mean=round(float(np.mean([e.total_migrations for e in evals])), 2),
        notes=notes,
    )


def _normalize_weights(w: OptimizerWeights) -> OptimizerWeights:
    total = w.sla + w.interference + w.balance + w.cost + w.migration
    if total <= 1e-6:
        return OptimizerWeights(
            sla=0.35, interference=0.25, balance=0.15, cost=0.15, migration=0.10
        )
    return OptimizerWeights(
        sla=round(w.sla / total, 4),
        interference=round(w.interference / total, 4),
        balance=round(w.balance / total, 4),
        cost=round(w.cost / total, 4),
        migration=round(w.migration / total, 4),
    )


def execute_optimization_run(
    db: Session,
    req: OptimizationRunRequest,
) -> OptimizationRunDetailOut:
    """Run feasible verification, NSGA-II / MILP / baselines, select trade-off, and persist."""
    run_id = f"opt-{uuid.uuid4().hex[:8]}"
    weights = _normalize_weights(req.weights or get_platform_settings(db).optimizer_weights)

    ctx: OptimizationProblemContext = build_problem_context(
        db,
        scenario=req.scenario,
        source=req.source,
        demand_override=req.demand_override_rps,
        synthetic_node_scale=req.synthetic_node_scale,
    )
    infeas_reasons = check_problem_feasibility(ctx, req.headroom_fraction)

    current_run = solve_current_baseline(
        ctx,
        headroom_fraction=req.headroom_fraction,
        migration_budget=req.migration_budget,
    )
    baselines: list[BaselineComparisonItem] = [
        _aggregate_comparison("current_k8s", [current_run], current_run.notes)
    ]

    warnings = list(ctx.warnings)
    if ctx.interference_measured_cells < ctx.interference_total_cells:
        warnings.append(
            f"Empirical Phase 5 interference covers {ctx.interference_measured_cells}/"
            f"{ctx.interference_total_cells} matrix cells; remaining co-location pairs use "
            "resource-aware estimates rather than zeros."
        )

    pareto_solutions: list[OptimizationSolutionOut] = []
    recommendation: OptimizationSolutionOut | None = None
    total_runtime_ms = current_run.runtime_ms
    feasible = False

    if infeas_reasons:
        # Mathematically infeasible problem -> do not fabricate a feasible placement
        cur_ev = current_run.solutions[0][1]
        cur_schema = eval_to_schema(
            cur_ev,
            solution_key="current_k8s",
            source_algorithm="current_k8s",
            is_selected=False,
            is_pareto=False,
        )
        _persist_run(
            db=db,
            run_id=run_id,
            req=req,
            ctx=ctx,
            weights=weights,
            status="infeasible",
            feasible=False,
            runtime_ms=total_runtime_ms,
            pareto_solutions=[],
            all_solutions=[cur_schema],
            recommendation=None,
            baselines=baselines,
            infeas_reasons=infeas_reasons,
            warnings=warnings,
        )
        return get_optimization_run(db, run_id)

    all_persisted_solutions: list[OptimizationSolutionOut] = [
        eval_to_schema(
            current_run.solutions[0][1],
            solution_key="current_k8s",
            source_algorithm="current_k8s",
        )
    ]

    run_greedy = req.algorithm in ("greedy", "compare_all")
    run_milp = req.algorithm in ("milp", "compare_all")
    run_nsga = req.algorithm in ("nsga2", "compare_all")

    greedy_sols: list[tuple] = []
    if run_greedy:
        g_out = solve_greedy_baseline(
            ctx,
            headroom_fraction=req.headroom_fraction,
            migration_budget=req.migration_budget,
        )
        total_runtime_ms += g_out.runtime_ms
        baselines.append(_aggregate_comparison("greedy", [g_out], g_out.notes))
        greedy_sols = g_out.solutions
        all_persisted_solutions.append(
            eval_to_schema(g_out.solutions[0][1], solution_key="greedy", source_algorithm="greedy")
        )

    milp_sols: list[tuple] = []
    if run_milp:
        m_out = solve_milp_reference(
            ctx,
            headroom_fraction=req.headroom_fraction,
            migration_budget=req.migration_budget,
            weights=weights,
        )
        total_runtime_ms += m_out.runtime_ms
        baselines.append(_aggregate_comparison("milp", [m_out], m_out.notes))
        milp_sols = m_out.solutions
        if m_out.solutions:
            all_persisted_solutions.append(
                eval_to_schema(m_out.solutions[0][1], solution_key="milp", source_algorithm="milp")
            )
        elif m_out.notes:
            infeas_reasons.append(m_out.notes)

    nsga_runs: list[SolverRunOutput] = []
    if run_nsga:
        for r_idx in range(req.repeat_seeds):
            n_out = solve_nsga2(
                ctx,
                population_size=req.population_size,
                generations=req.generations,
                seed=req.seed + r_idx,
                headroom_fraction=req.headroom_fraction,
                migration_budget=req.migration_budget,
            )
            nsga_runs.append(n_out)
            total_runtime_ms += n_out.runtime_ms
        baselines.append(
            _aggregate_comparison(
                "nsga2",
                nsga_runs,
                nsga_runs[0].notes if nsga_runs else None,
            )
        )

    # Pick Pareto front & selected recommendation from primary algorithm
    if run_nsga and nsga_runs and nsga_runs[0].solutions:
        pareto_solutions, recommendation = select_recommendation(
            nsga_runs[0].solutions, weights, "nsga2"
        )
        all_persisted_solutions.extend(pareto_solutions)
        feasible = recommendation is not None
    elif req.algorithm == "milp" and milp_sols:
        pareto_solutions, recommendation = select_recommendation(milp_sols, weights, "milp")
        feasible = recommendation is not None
    elif req.algorithm == "greedy" and greedy_sols:
        pareto_solutions, recommendation = select_recommendation(greedy_sols, weights, "greedy")
        feasible = recommendation is not None
    else:
        # Migration budget or strict constraint prevented any feasible solution
        feasible = False
        if not infeas_reasons:
            infeas_reasons.append(
                "No feasible solution satisfied all hard capacity, demand, and migration "
                "budget constraints."
            )

    _persist_run(
        db=db,
        run_id=run_id,
        req=req,
        ctx=ctx,
        weights=weights,
        status="completed" if feasible else "infeasible",
        feasible=feasible,
        runtime_ms=round(total_runtime_ms, 2),
        pareto_solutions=pareto_solutions,
        all_solutions=all_persisted_solutions,
        recommendation=recommendation,
        baselines=baselines,
        infeas_reasons=infeas_reasons,
        warnings=warnings,
    )
    return get_optimization_run(db, run_id)


def _persist_run(
    *,
    db: Session,
    run_id: str,
    req: OptimizationRunRequest,
    ctx: OptimizationProblemContext,
    weights: OptimizerWeights,
    status: str,
    feasible: bool,
    runtime_ms: float,
    pareto_solutions: list[OptimizationSolutionOut],
    all_solutions: list[OptimizationSolutionOut],
    recommendation: OptimizationSolutionOut | None,
    baselines: list[BaselineComparisonItem],
    infeas_reasons: list[str],
    warnings: list[str],
) -> None:
    cfg_payload = req.model_dump()
    cfg_payload["weights_used"] = weights.model_dump()
    snap_payload = {
        "nodes": [n.model_dump() for n in ctx.nodes],
        "demand_rps": ctx.demand_rps,
        "interference_measured_cells": ctx.interference_measured_cells,
        "interference_total_cells": ctx.interference_total_cells,
    }

    db.add(
        OptimizationRunRecord(
            id=run_id,
            scenario=req.scenario,
            algorithm=req.algorithm,
            data_source=ctx.data_source,
            data_provenance=ctx.data_provenance.value,
            status=status,
            feasible=feasible,
            seed=req.seed,
            population_size=req.population_size,
            generations=req.generations,
            runtime_ms=runtime_ms,
            pareto_count=len(pareto_solutions),
            config_json=json.dumps(cfg_payload),
            snapshot_json=json.dumps(snap_payload),
            recommendation_json=recommendation.model_dump_json() if recommendation else None,
            baselines_json=json.dumps([b.model_dump() for b in baselines]),
            infeasibility_reasons_json=json.dumps(infeas_reasons),
            warnings_json=json.dumps(warnings),
        )
    )

    for sol in all_solutions:
        db.add(
            OptimizationSolutionRecord(
                run_id=run_id,
                solution_key=sol.solution_key,
                source_algorithm=sol.source_algorithm,
                is_selected=sol.is_selected,
                is_pareto=sol.is_pareto,
                feasible=sol.feasible,
                j_sla=sol.objectives.j_sla,
                j_intf=sol.objectives.j_intf,
                j_bal=sol.objectives.j_bal,
                j_cost=sol.objectives.j_cost,
                j_mig=sol.objectives.j_mig,
                checkout_latency_ms=sol.checkout_latency_ms,
                sla_violation_rate=sol.sla_violation_rate,
                total_replicas=sol.total_replicas,
                total_migrations=sol.total_migrations,
                interference_coverage_pct=sol.interference_coverage_pct,
                payload_json=sol.model_dump_json(),
            )
        )
    db.commit()


def _record_to_detail(db: Session, rec: OptimizationRunRecord) -> OptimizationRunDetailOut:
    cfg = json.loads(rec.config_json or "{}")
    snap = json.loads(rec.snapshot_json or "{}")
    weights = OptimizerWeights(**cfg.get("weights_used", {
        "sla": 0.35, "interference": 0.25, "balance": 0.15, "cost": 0.15, "migration": 0.10
    }))

    sol_rows = db.scalars(
        select(OptimizationSolutionRecord)
        .where(
            OptimizationSolutionRecord.run_id == rec.id,
            OptimizationSolutionRecord.is_pareto.is_(True),
        )
        .order_by(OptimizationSolutionRecord.id.asc())
    ).all()
    pareto = [OptimizationSolutionOut(**json.loads(r.payload_json)) for r in sol_rows]
    rec_out = (
        OptimizationSolutionOut(**json.loads(rec.recommendation_json))
        if rec.recommendation_json
        else None
    )
    baselines = [BaselineComparisonItem(**b) for b in json.loads(rec.baselines_json or "[]")]

    return OptimizationRunDetailOut(
        id=rec.id,
        scenario=rec.scenario,
        algorithm=rec.algorithm,
        data_source=rec.data_source,
        data_provenance=DataProvenance(rec.data_provenance),
        status=rec.status,
        feasible=rec.feasible,
        seed=rec.seed,
        population_size=rec.population_size,
        generations=rec.generations,
        runtime_ms=rec.runtime_ms,
        pareto_count=rec.pareto_count,
        weights_used=weights,
        headroom_fraction=float(cfg.get("headroom_fraction", 0.10)),
        migration_budget=cfg.get("migration_budget"),
        demand_rps=snap.get("demand_rps", {}),
        selected_recommendation=rec_out,
        pareto_solutions=pareto,
        baseline_comparisons=baselines,
        infeasibility_reasons=json.loads(rec.infeasibility_reasons_json or "[]"),
        warnings=json.loads(rec.warnings_json or "[]"),
        assumptions=_ASSUMPTIONS,
        proposal_only=True,
        created_at=_ensure_utc(rec.created_at),
    )


def get_optimization_run(db: Session, run_id: str) -> OptimizationRunDetailOut:
    rec = db.get(OptimizationRunRecord, run_id)
    if rec is None:
        raise NotFoundError(f"Optimization run '{run_id}' not found")
    return _record_to_detail(db, rec)


def list_optimization_runs(db: Session, limit: int = 20) -> list[OptimizationRunDetailOut]:
    rows = db.scalars(
        select(OptimizationRunRecord)
        .order_by(desc(OptimizationRunRecord.created_at))
        .limit(limit)
    ).all()
    return [_record_to_detail(db, r) for r in rows]


def get_optimization_overview(db: Session) -> OptimizationOverviewOut:
    readiness = get_optimization_readiness(db)
    history = list_optimization_runs(db, limit=15)
    ctx = build_problem_context(db, scenario="steady", source="auto")
    return OptimizationOverviewOut(
        readiness=readiness,
        latest_run=history[0] if history else None,
        history=history,
        nodes_preview=ctx.nodes,
        meta={
            "proposal_only": True,
            "k8s_execution_enabled": False,
        },
    )
