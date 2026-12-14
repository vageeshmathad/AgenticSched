"""15-stage closed-loop adaptive scheduling orchestrator integrating Phases 4-10."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agent.supervisor import run_decision_cycle
from app.core.auth import AuthenticatedActor
from app.core.exceptions import AppError
from app.execution.service import create_execution_plan
from app.forecasting.service import get_latest_class_forecasts
from app.interference.service import get_interference_overview
from app.models.agent import AgentRecommendationRecord
from app.models.execution import ExecutionPlanRecord, ExecutionRunRecord
from app.models.orchestration import (
    OrchestrationBenchmarkMetricRecord,
    OrchestrationCycleRecord,
    OrchestrationExperimentRecord,
)
from app.models.platform import PlatformSettingRecord
from app.monitoring.collector import collect_monitoring_snapshot
from app.orchestration.stability import (
    STALE_CYCLE_LEASE_SEC,
    check_stability_guards,
    recover_interrupted_cycles,
    touch_cycle_heartbeat,
)
from app.scheduling.service import get_scheduling_overview
from app.schemas.agent import AgentDecisionRunRequest
from app.schemas.common import DataProvenance
from app.schemas.execution import ExecutionPlanCreateIn
from app.schemas.orchestration import (
    OrchestrationBenchmarkMetricOut,
    OrchestrationCycleOut,
    OrchestrationCycleRunIn,
    OrchestrationExperimentOut,
    OrchestrationOverviewOut,
    OrchestrationPolicyConfigOut,
    OrchestrationStageOut,
)

ORCHESTRATION_POLICY_KEY = "orchestration_policy_config"
_ORCH_LOCK = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def get_orchestration_policy(db: Session) -> OrchestrationPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, ORCHESTRATION_POLICY_KEY)
    if rec is None:
        cfg = OrchestrationPolicyConfigOut()
        db.add(
            PlatformSettingRecord(key=ORCHESTRATION_POLICY_KEY, value_json=cfg.model_dump_json())
        )
        db.commit()
        return cfg
    return OrchestrationPolicyConfigOut.model_validate_json(rec.value_json)


def update_orchestration_policy(
    db: Session, payload: OrchestrationPolicyConfigOut, actor: AuthenticatedActor
) -> OrchestrationPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, ORCHESTRATION_POLICY_KEY)
    if rec is None:
        db.add(
            PlatformSettingRecord(
                key=ORCHESTRATION_POLICY_KEY, value_json=payload.model_dump_json()
            )
        )
    else:
        rec.value_json = payload.model_dump_json()
    db.commit()
    return payload


def _cycle_to_out(rec: OrchestrationCycleRecord) -> OrchestrationCycleOut:
    return OrchestrationCycleOut(
        id=rec.id,
        idempotency_key=rec.idempotency_key,
        trigger_type=rec.trigger_type,
        scenario=rec.scenario,
        control_mode=rec.control_mode,  # type: ignore[arg-type]
        status=rec.status,
        current_stage=rec.current_stage,
        stages=[OrchestrationStageOut(**s) for s in json.loads(rec.stages_json or "[]")],
        pre_metrics=json.loads(rec.pre_metrics_json or "{}"),
        post_metrics=json.loads(rec.post_metrics_json or "{}"),
        outcome_comparison=json.loads(rec.outcome_comparison_json or "{}"),
        warnings=json.loads(rec.warnings_json or "[]"),
        workload_confounder_detected=rec.workload_confounder_detected,
        decision_id=rec.decision_id,
        recommendation_id=rec.recommendation_id,
        execution_plan_id=rec.execution_plan_id,
        execution_run_id=rec.execution_run_id,
        summary=rec.summary,
        started_at=_ensure_utc(rec.started_at),
        last_heartbeat_at=_ensure_utc(rec.last_heartbeat_at) if rec.last_heartbeat_at else None,
        lease_expires_at=_ensure_utc(rec.lease_expires_at) if rec.lease_expires_at else None,
        completed_at=_ensure_utc(rec.completed_at) if rec.completed_at else None,
    )


def _add_stage(
    stages: list[dict[str, Any]],
    order: int,
    name: str,
    status: str,
    detail: str,
    evidence_ref: str | None = None,
) -> None:
    stages.append(
        {
            "stage_order": order,
            "stage_name": name,
            "status": status,
            "evidence_ref": evidence_ref,
            "detail": detail,
            "timestamp": _utcnow().isoformat(),
        }
    )


def run_closed_loop_cycle(
    db: Session,
    payload: OrchestrationCycleRunIn,
    *,
    actor: AuthenticatedActor | None = None,
) -> OrchestrationCycleOut:
    """Execute the 15-stage adaptive scheduling control loop with atomic reservation."""
    with _ORCH_LOCK:
        if payload.idempotency_key:
            existing = db.scalars(
                select(OrchestrationCycleRecord).where(
                    OrchestrationCycleRecord.idempotency_key == payload.idempotency_key
                )
            ).first()
            if existing is not None:
                return _cycle_to_out(existing)

        policy = get_orchestration_policy(db)
        running_rows = db.scalars(
            select(OrchestrationCycleRecord).where(OrchestrationCycleRecord.status == "running")
        ).all()
        cycle_id = f"ocyc-{uuid.uuid4().hex[:8]}"
        if len(running_rows) >= policy.max_concurrent_cycles:
            skip_rec = OrchestrationCycleRecord(
                id=cycle_id,
                idempotency_key=payload.idempotency_key,
                trigger_type=payload.trigger_type,
                scenario=payload.scenario,
                control_mode=policy.control_mode,
                status="skipped_cooldown",
                current_stage="reserve",
                stages_json="[]",
                warnings_json=json.dumps(
                    [f"Max concurrent cycles ({policy.max_concurrent_cycles}) active."]
                ),
                summary=f"Max concurrent cycles ({policy.max_concurrent_cycles}) active.",
                completed_at=_utcnow(),
            )
            db.add(skip_rec)
            db.commit()
            return _cycle_to_out(skip_rec)

        now = _utcnow()
        rec = OrchestrationCycleRecord(
            id=cycle_id,
            idempotency_key=payload.idempotency_key,
            trigger_type=payload.trigger_type,
            scenario=payload.scenario,
            control_mode=policy.control_mode,
            status="running",
            current_stage="observe",
            stages_json="[]",
            summary="Reserved closed-loop orchestration cycle.",
            started_at=now,
            last_heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=STALE_CYCLE_LEASE_SEC),
        )
        db.add(rec)
        db.commit()

    stages: list[dict[str, Any]] = []
    warnings: list[str] = []

    try:
        # 1. Observe (Phase 4 & Phase 9)
        mon = collect_monitoring_snapshot(db, window="5m", persist=False)
        sched = get_scheduling_overview(db)
        pre_metrics = {
            "prometheus_reachable": mon.freshness.prometheus_reachable,
            "p95_latency_ms": sched.p95_latency_ms,
            "mean_queue_wait_ms": sched.mean_queue_wait_ms,
            "checkout_sla_compliance_rate": sched.checkout_sla_compliance_rate,
            "queue_depth": sched.queue.total_depth,
            "requests_processed": sched.total_requests_processed,
        }
        _add_stage(
            stages,
            1,
            "observe",
            "completed",
            (
                f"Collected monitoring (prom={mon.freshness.prometheus_reachable}) "
                "and scheduler telemetry."
            ),
            evidence_ref=f"prom:{mon.freshness.prometheus_reachable}",
        )
        rec.pre_metrics_json = json.dumps(pre_metrics)
        rec.stages_json = json.dumps(stages)
        rec.current_stage = "detect_condition"
        touch_cycle_heartbeat(db, rec)

        # 2. Detect operational condition + stability check
        stab = check_stability_guards(
            db,
            policy=policy,
            scenario=payload.scenario,
            observed_latency_ms=(
                sched.p95_latency_ms if sched.total_requests_processed > 0 else None
            ),
            bypass_cooldown=payload.bypass_cooldown,
            exclude_cycle_id=cycle_id,
        )
        if not stab.allowed:
            _add_stage(stages, 2, "detect_condition", "skipped", stab.reason)
            rec.status = stab.skip_status or "skipped_cooldown"
            rec.current_stage = "detect_condition"
            rec.stages_json = json.dumps(stages)
            rec.warnings_json = json.dumps([stab.reason])
            rec.summary = stab.reason
            rec.completed_at = _utcnow()
            db.commit()
            return _cycle_to_out(rec)

        _add_stage(
            stages,
            2,
            "detect_condition",
            "completed",
            f"Scenario '{payload.scenario}' active via trigger '{payload.trigger_type}'.",
        )

        # 3. Predict future workload (Phase 6)
        fc = get_latest_class_forecasts(db)
        chk_fc = next((f for f in fc if f.request_class == "checkout"), None)
        _add_stage(
            stages,
            3,
            "predict_workload",
            "completed" if fc else "skipped",
            (
                f"Checkout peak forecast={chk_fc.peak_predicted_rps:.2f} RPS."
                if chk_fc and chk_fc.peak_predicted_rps is not None
                else "No fresh checkout forecast; proceeding with observed load."
            ),
        )

        # 4. Assess interference & resource pressure (Phase 5)
        intf = get_interference_overview(db)
        _add_stage(
            stages,
            4,
            "assess_interference",
            "completed",
            f"Interference matrix cells={len(intf.matrix.cells)} inspected.",
        )

        # 5. Evaluate scheduling strategies (Phase 9)
        _add_stage(
            stages,
            5,
            "evaluate_scheduling",
            "completed",
            (
                f"Active request policy='{sched.active_policy.active_policy}', "
                f"checkout SLA compliance={sched.checkout_sla_compliance_rate * 100:.1f}%."
            ),
        )
        rec.stages_json = json.dumps(stages)
        rec.current_stage = "run_optimization"
        touch_cycle_heartbeat(db, rec)

        # Observe-only stops cleanly before optimization/execution mutations
        if policy.control_mode == "observe_only":
            for idx, name in enumerate(
                [
                    "run_optimization",
                    "generate_recommendation",
                    "validate_constraints",
                    "create_execution_plan",
                    "obtain_human_approval",
                    "execute_approved_actions",
                    "verify_k8s_state",
                    "measure_post_performance",
                    "compare_pre_post",
                    "record_outcome",
                ],
                start=6,
            ):
                _add_stage(
                    stages,
                    idx,
                    name,
                    "completed" if name == "record_outcome" else "skipped",
                    "Observe-only mode: no optimization/execution actions triggered.",
                )
            rec.status = "completed_observe_only"
            rec.current_stage = "record_outcome"
            rec.stages_json = json.dumps(stages)
            rec.summary = "Observe-only cycle completed (execution skipped)."
            rec.completed_at = _utcnow()
            db.commit()
            return _cycle_to_out(rec)

        # 6-8. Run optimization + generate recommendation + validate constraints (Phases 7-8)
        dec = run_decision_cycle(
            db,
            AgentDecisionRunRequest(
                scenario=payload.scenario,  # type: ignore[arg-type]
                trigger="scheduled_check",
                source="auto",
                seed=42,
                idempotency_key=f"orch-{cycle_id}",
            ),
        )
        rec_id = dec.recommendation.id if dec.recommendation else None
        _add_stage(
            stages,
            6,
            "run_optimization",
            "completed" if dec.recommendation else "failed",
            f"Agent decision {dec.id} invoked optimization.",
            evidence_ref=dec.id,
        )
        _add_stage(
            stages,
            7,
            "generate_recommendation",
            "completed" if rec_id else "failed",
            dec.summary,
            evidence_ref=rec_id,
        )
        val_ok = bool(dec.recommendation and dec.recommendation.validation_passed)
        _add_stage(
            stages,
            8,
            "validate_constraints",
            "completed" if val_ok else "failed",
            f"Phase 8 validation passed={val_ok}.",
            evidence_ref=rec_id,
        )
        rec.decision_id = dec.id
        rec.recommendation_id = rec_id
        rec.stages_json = json.dumps(stages)
        rec.current_stage = "create_execution_plan"
        db.commit()

        if policy.control_mode == "recommendation_only" or not val_ok or rec_id is None:
            for idx, name in enumerate(
                [
                    "create_execution_plan",
                    "obtain_human_approval",
                    "execute_approved_actions",
                    "verify_k8s_state",
                    "measure_post_performance",
                    "compare_pre_post",
                    "record_outcome",
                ],
                start=9,
            ):
                _add_stage(
                    stages,
                    idx,
                    name,
                    "completed" if (name == "record_outcome" and val_ok) else "skipped",
                    f"Stopped at '{policy.control_mode}' boundary (valid={val_ok}).",
                )
            rec.status = "completed_recommendation_only" if val_ok else "failed"
            rec.current_stage = "record_outcome"
            rec.stages_json = json.dumps(stages)
            rec.summary = (
                f"Recommendation {rec_id or 'none'} generated under {policy.control_mode}."
            )
            rec.completed_at = _utcnow()
            db.commit()
            return _cycle_to_out(rec)

        # 9-10. Human-approved execution mode: requires approved rec + operator/admin actor
        plan_id: str | None = None
        rec_row = db.get(AgentRecommendationRecord, rec_id)
        if actor is not None and rec_row is not None and rec_row.status == "approved":
            try:
                plan = create_execution_plan(
                    db,
                    ExecutionPlanCreateIn(
                        recommendation_id=rec_id,
                        target_namespace="ecommerce",
                        target_deployment=payload.target_deployment,
                    ),
                    actor,
                )
                plan_id = plan.id
                _add_stage(
                    stages,
                    9,
                    "create_execution_plan",
                    "completed",
                    f"Created Phase 10 plan {plan.id} (16-point valid={plan.validation_passed}).",
                    evidence_ref=plan.id,
                )
                _add_stage(
                    stages,
                    10,
                    "obtain_human_approval",
                    "awaiting_approval",
                    (
                        f"Plan {plan.id} awaits RBAC operator/admin approval "
                        f"(hash={plan.plan_hash[:12]})."
                    ),
                    evidence_ref=plan.id,
                )
            except Exception as exc:
                warnings.append(f"Execution plan creation blocked: {exc}")
                _add_stage(stages, 9, "create_execution_plan", "failed", str(exc))
                _add_stage(
                    stages, 10, "obtain_human_approval", "skipped", "Plan creation did not succeed."
                )
        else:
            msg = (
                "Recommendation awaits Phase 8 human approval before Phase 10 plan creation."
                if (rec_row is None or rec_row.status != "approved")
                else "Operator/admin JWT required to create Phase 10 execution plan."
            )
            _add_stage(
                stages, 9, "create_execution_plan", "awaiting_approval", msg, evidence_ref=rec_id
            )
            _add_stage(stages, 10, "obtain_human_approval", "awaiting_approval", msg)

        for idx, name in enumerate(
            [
                "execute_approved_actions",
                "verify_k8s_state",
                "measure_post_performance",
                "compare_pre_post",
                "record_outcome",
            ],
            start=11,
        ):
            _add_stage(
                stages,
                idx,
                name,
                "skipped",
                "Awaiting Phase 10 human approval & execution.",
            )

        rec.status = "awaiting_approval"
        rec.current_stage = "obtain_human_approval"
        rec.stages_json = json.dumps(stages)
        rec.warnings_json = json.dumps(warnings)
        rec.execution_plan_id = plan_id
        rec.summary = (
            f"Cycle {cycle_id} awaiting human approval "
            f"(rec={rec_id}, plan={plan_id or 'pending_rec_approval'})."
        )
        db.commit()
        return _cycle_to_out(rec)
    except Exception as exc:
        _add_stage(
            stages,
            len(stages) + 1,
            rec.current_stage or "error",
            "failed",
            f"Cycle failed: {exc}",
        )
        rec.status = "failed"
        rec.stages_json = json.dumps(stages)
        rec.warnings_json = json.dumps([*warnings, str(exc)])
        rec.summary = f"Cycle failed at {rec.current_stage}: {exc}"
        rec.completed_at = _utcnow()
        db.commit()
        return _cycle_to_out(rec)


def evaluate_cycle_post_execution(
    db: Session, cycle_id: str, execution_run_id: str
) -> OrchestrationCycleOut:
    """Stages 11-15: verify K8s execution, measure post-metrics, detect workload confounders."""
    cyc = db.get(OrchestrationCycleRecord, cycle_id)
    if cyc is None:
        raise AppError(f"Cycle '{cycle_id}' not found.", code="not_found", status_code=404)
    run = db.get(ExecutionRunRecord, execution_run_id)
    if run is None:
        raise AppError(
            f"Execution run '{execution_run_id}' not found.", code="not_found", status_code=404
        )

    plan = db.get(ExecutionPlanRecord, run.plan_id)
    sched_post = get_scheduling_overview(db)
    pre = json.loads(cyc.pre_metrics_json or "{}")
    post = {
        "p95_latency_ms": sched_post.p95_latency_ms,
        "mean_queue_wait_ms": sched_post.mean_queue_wait_ms,
        "checkout_sla_compliance_rate": sched_post.checkout_sla_compliance_rate,
        "requests_processed": sched_post.total_requests_processed,
        "run_status": run.status,
    }

    pre_reqs = float(pre.get("requests_processed") or 0)
    post_reqs = float(post["requests_processed"] or 0)
    confounder = pre_reqs > 0 and abs(post_reqs - pre_reqs) / pre_reqs > 0.20

    lat_delta = round(post["p95_latency_ms"] - float(pre.get("p95_latency_ms") or 0.0), 2)
    comparison = {
        "p95_latency_delta_ms": lat_delta,
        "sla_compliance_delta": round(
            post["checkout_sla_compliance_rate"]
            - float(pre.get("checkout_sla_compliance_rate") or 0.0),
            4,
        ),
        "workload_confounder_detected": confounder,
        "attribution_note": (
            "Workload volume shifted >20%; cannot attribute latency delta solely to scaling."
            if confounder
            else "Workload volume comparable across pre/post observation windows."
        ),
    }

    stages = json.loads(cyc.stages_json or "[]")
    # Update stages 11..15 cleanly
    stages = [s for s in stages if s["stage_order"] <= 10]
    _add_stage(
        stages,
        11,
        "execute_approved_actions",
        "completed" if run.status == "succeeded" else "failed",
        f"Execution run {run.id} finished with status={run.status}.",
        evidence_ref=run.id,
    )
    _add_stage(
        stages,
        12,
        "verify_k8s_state",
        "completed" if run.status == "succeeded" else "failed",
        f"Plan {plan.id if plan else ''} status={plan.status if plan else 'unknown'}.",
        evidence_ref=run.id,
    )
    _add_stage(
        stages,
        13,
        "measure_post_performance",
        "completed",
        f"Post P95={post['p95_latency_ms']}ms, "
        f"SLA={post['checkout_sla_compliance_rate']*100:.1f}%.",
    )
    _add_stage(
        stages,
        14,
        "compare_pre_post",
        "completed",
        comparison["attribution_note"],
    )
    _add_stage(
        stages,
        15,
        "record_outcome",
        "completed",
        f"Closed-loop cycle {cyc.id} persisted.",
    )

    cyc.stages_json = json.dumps(stages)
    cyc.post_metrics_json = json.dumps(post)
    cyc.outcome_comparison_json = json.dumps(comparison)
    cyc.workload_confounder_detected = confounder
    cyc.execution_run_id = run.id
    cyc.current_stage = "record_outcome"
    cyc.status = "completed" if run.status == "succeeded" else run.status
    cyc.completed_at = _utcnow()
    cyc.summary = (
        f"Closed-loop verified (run={run.status}, lat_delta={lat_delta:+.1f}ms, "
        f"confounder={confounder})."
    )
    db.commit()
    return _cycle_to_out(cyc)


def _exp_to_out(db: Session, exp: OrchestrationExperimentRecord) -> OrchestrationExperimentOut:
    rows = db.scalars(
        select(OrchestrationBenchmarkMetricRecord).where(
            OrchestrationBenchmarkMetricRecord.experiment_id == exp.id
        )
    ).all()
    return OrchestrationExperimentOut(
        id=exp.id,
        scenario=exp.scenario,
        seed=exp.seed,
        repeat_seeds=exp.repeat_seeds,
        request_count=exp.request_count,
        concurrency=exp.concurrency,
        provenance=DataProvenance(exp.provenance),
        status=exp.status,
        created_at=_ensure_utc(exp.created_at),
        metrics=[
            OrchestrationBenchmarkMetricOut(
                experiment_id=r.experiment_id,
                scenario=r.scenario,
                strategy=r.strategy,
                sample_count=r.sample_count,
                checkout_success_mean=r.checkout_success_mean,
                checkout_success_std=r.checkout_success_std,
                p95_latency_mean_ms=r.p95_latency_mean_ms,
                p95_latency_std_ms=r.p95_latency_std_ms,
                p99_latency_mean_ms=r.p99_latency_mean_ms,
                sla_violation_rate_mean=r.sla_violation_rate_mean,
                throughput_rps_mean=r.throughput_rps_mean,
                jains_fairness_mean=r.jains_fairness_mean,
                starvation_incidents_mean=r.starvation_incidents_mean,
                resource_efficiency_score=r.resource_efficiency_score,
                interference_score=r.interference_score,
                scaling_actions_count=r.scaling_actions_count,
                execution_overhead_ms=r.execution_overhead_ms,
                stability_score=r.stability_score,
                rollback_count=r.rollback_count,
                submitted_count_mean=r.submitted_count_mean,
                completed_count_mean=r.completed_count_mean,
                dropped_count_mean=r.dropped_count_mean,
                expired_count_mean=r.expired_count_mean,
                failed_count_mean=r.failed_count_mean,
                completion_rate_mean=r.completion_rate_mean,
                oscillation_events_count=r.oscillation_events_count,
            )
            for r in rows
        ],
    )


def get_orchestration_overview(db: Session) -> OrchestrationOverviewOut:
    recovered = recover_interrupted_cycles(db)
    policy = get_orchestration_policy(db)
    cycles = db.scalars(
        select(OrchestrationCycleRecord).order_by(desc(OrchestrationCycleRecord.started_at)).limit(25)
    ).all()
    exps = db.scalars(
        select(OrchestrationExperimentRecord)
        .order_by(desc(OrchestrationExperimentRecord.created_at))
        .limit(12)
    ).all()
    exp_outs = [_exp_to_out(db, e) for e in exps]
    cyc_outs = [_cycle_to_out(c) for c in cycles]

    return OrchestrationOverviewOut(
        status="active",
        policy=policy,
        provenance=DataProvenance.ACTUAL if cyc_outs else (
            DataProvenance.SYNTHETIC if exp_outs else DataProvenance.UNAVAILABLE
        ),
        active_cycles=sum(
            1 for c in cycles if c.status in ("running", "awaiting_approval", "executing")
        ),
        completed_cycles=sum(
            1
            for c in cycles
            if c.status
            in ("completed", "completed_observe_only", "completed_recommendation_only")
        ),
        interrupted_recovered=recovered,
        latest_cycle=cyc_outs[0] if cyc_outs else None,
        cycles=cyc_outs,
        experiments=exp_outs,
        latest_comparison=exp_outs[0].metrics if exp_outs else [],
        notes=[
            f"Control mode: {policy.control_mode} (default observe_only).",
            (
                f"Stability: cooldown={policy.cooldown_sec}s, "
                f"hysteresis={policy.hysteresis_latency_delta_ms}ms, "
                f"max_actions/hr={policy.max_actions_per_hour}."
            ),
        ],
    )
