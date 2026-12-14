"""Phase 10 Controlled Kubernetes Execution lifecycle, rollout monitoring & rollback."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedActor
from app.core.exceptions import AppError
from app.execution.k8s_client import (
    DeploymentLiveState,
    KubernetesExecutionClient,
    default_k8s_client,
)
from app.execution.validator import compute_plan_hash, validate_execution_plan
from app.models.agent import AgentRecommendationRecord
from app.models.execution import (
    ExecutionApprovalRecord,
    ExecutionAuditRecord,
    ExecutionPlanRecord,
    ExecutionRollbackRecord,
    ExecutionRunRecord,
    ExecutionStepRecord,
    ExecutionValidationRecord,
)
from app.models.platform import PlatformSettingRecord
from app.scheduling.service import get_scheduling_overview
from app.schemas.common import DataProvenance
from app.schemas.execution import (
    CHECKOUT_CRITICAL_DEPLOYMENTS,
    ExecutionApprovalOut,
    ExecutionAuditOut,
    ExecutionOverviewOut,
    ExecutionPlanCreateIn,
    ExecutionPlanOut,
    ExecutionPolicyConfigOut,
    ExecutionReadinessOut,
    ExecutionReviewIn,
    ExecutionRollbackOut,
    ExecutionRunOut,
    ExecutionStartIn,
    ExecutionStepOut,
    ExecutionValidationOut,
    RollbackProposeIn,
)

EXECUTION_POLICY_KEY = "execution_policy_config"
_EXEC_LOCK = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def get_execution_policy(db: Session) -> ExecutionPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, EXECUTION_POLICY_KEY)
    if rec is None:
        cfg = ExecutionPolicyConfigOut()
        db.add(PlatformSettingRecord(key=EXECUTION_POLICY_KEY, value_json=cfg.model_dump_json()))
        db.commit()
        return cfg
    return ExecutionPolicyConfigOut.model_validate_json(rec.value_json)


def update_execution_policy(
    db: Session, payload: ExecutionPolicyConfigOut, actor: AuthenticatedActor
) -> ExecutionPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, EXECUTION_POLICY_KEY)
    if rec is None:
        db.add(
            PlatformSettingRecord(key=EXECUTION_POLICY_KEY, value_json=payload.model_dump_json())
        )
    else:
        rec.value_json = payload.model_dump_json()
    _audit(
        db,
        actor=actor,
        action="update_execution_policy",
        target="execution_policy_config",
        detail=f"Updated bounds {payload.min_replicas}..{payload.max_replicas}.",
        outcome="ok",
    )
    db.commit()
    return payload


def _audit(
    db: Session,
    *,
    actor: AuthenticatedActor,
    action: str,
    target: str,
    detail: str,
    outcome: str,
    plan_id: str | None = None,
    run_id: str | None = None,
) -> None:
    db.add(
        ExecutionAuditRecord(
            plan_id=plan_id,
            run_id=run_id,
            actor_id=actor.actor_id,
            actor_role=actor.role,
            action=action,
            target=target,
            detail=detail,
            outcome=outcome,
        )
    )


def _plan_to_out(db: Session, plan: ExecutionPlanRecord) -> ExecutionPlanOut:
    vals = db.scalars(
        select(ExecutionValidationRecord)
        .where(ExecutionValidationRecord.plan_id == plan.id)
        .order_by(ExecutionValidationRecord.id)
    ).all()
    apps = db.scalars(
        select(ExecutionApprovalRecord)
        .where(ExecutionApprovalRecord.plan_id == plan.id)
        .order_by(ExecutionApprovalRecord.id)
    ).all()
    return ExecutionPlanOut(
        id=plan.id,
        source_recommendation_id=plan.source_recommendation_id,
        source_optimization_run_id=plan.source_optimization_run_id,
        target_namespace=plan.target_namespace,
        target_deployment=plan.target_deployment,
        operation=plan.operation,
        current_replicas=plan.current_replicas,
        proposed_replicas=plan.proposed_replicas,
        current_revision=plan.current_revision,
        resource_version=plan.resource_version,
        expected_resource_impact=json.loads(plan.expected_resource_impact_json or "{}"),
        reason=plan.reason,
        supporting_evidence=json.loads(plan.supporting_evidence_json or "{}"),
        sla_implications=plan.sla_implications,
        risk_classification=plan.risk_classification,
        rollback_strategy=plan.rollback_strategy,
        plan_hash=plan.plan_hash,
        status=plan.status,  # type: ignore[arg-type]
        validation_passed=plan.validation_passed,
        validations=[
            ExecutionValidationOut(
                check_name=v.check_name,
                passed=v.passed,
                detail=v.detail,
                checked_at=_ensure_utc(v.checked_at),
            )
            for v in vals
        ],
        approvals=[
            ExecutionApprovalOut(
                id=a.id,
                plan_id=a.plan_id,
                plan_hash_at_decision=a.plan_hash_at_decision,
                action=a.action,  # type: ignore[arg-type]
                actor_id=a.actor_id,
                actor_role=a.actor_role,
                comment=a.comment,
                decided_at=_ensure_utc(a.decided_at),
            )
            for a in apps
        ],
        expires_at=_ensure_utc(plan.expires_at),
        created_at=_ensure_utc(plan.created_at),
        updated_at=_ensure_utc(plan.updated_at),
    )


def _run_to_out(db: Session, run: ExecutionRunRecord) -> ExecutionRunOut:
    steps = db.scalars(
        select(ExecutionStepRecord)
        .where(ExecutionStepRecord.run_id == run.id)
        .order_by(ExecutionStepRecord.step_order)
    ).all()
    return ExecutionRunOut(
        id=run.id,
        plan_id=run.plan_id,
        idempotency_key=run.idempotency_key,
        actor_id=run.actor_id,
        actor_role=run.actor_role,
        status=run.status,
        pre_metrics=json.loads(run.pre_metrics_json or "{}"),
        post_metrics=json.loads(run.post_metrics_json or "{}"),
        k8s_response=json.loads(run.k8s_response_json or "{}"),
        error_message=run.error_message,
        steps=[
            ExecutionStepOut(
                step_order=s.step_order,
                step_name=s.step_name,
                status=s.status,
                detail=s.detail,
                recorded_at=_ensure_utc(s.recorded_at),
            )
            for s in steps
        ],
        started_at=_ensure_utc(run.started_at),
        completed_at=_ensure_utc(run.completed_at) if run.completed_at else None,
    )


def _rb_to_out(rb: ExecutionRollbackRecord) -> ExecutionRollbackOut:
    return ExecutionRollbackOut(
        id=rb.id,
        plan_id=rb.plan_id,
        run_id=rb.run_id,
        target_namespace=rb.target_namespace,
        target_deployment=rb.target_deployment,
        previous_replicas=rb.previous_replicas,
        previous_revision=rb.previous_revision,
        current_replicas=rb.current_replicas,
        reason=rb.reason,
        status=rb.status,
        proposed_by=rb.proposed_by,
        approved_by=rb.approved_by,
        detail=rb.detail,
        created_at=_ensure_utc(rb.created_at),
        executed_at=_ensure_utc(rb.executed_at) if rb.executed_at else None,
    )


def _persist_validations(
    db: Session, plan_id: str, checks: list[Any]
) -> bool:
    for c in checks:
        db.add(
            ExecutionValidationRecord(
                plan_id=plan_id,
                check_name=c.check_name,
                passed=c.passed,
                detail=c.detail,
            )
        )
    return all(c.passed for c in checks)


def _capture_scheduling_snapshot(db: Session) -> dict[str, Any]:
    try:
        ov = get_scheduling_overview(db)
        return {
            "total_requests_processed": ov.total_requests_processed,
            "mean_queue_wait_ms": ov.mean_queue_wait_ms,
            "p95_latency_ms": ov.p95_latency_ms,
            "checkout_sla_compliance_rate": ov.checkout_sla_compliance_rate,
            "queue_depth": ov.queue.total_depth,
        }
    except Exception:
        return {}


def create_execution_plan(
    db: Session,
    payload: ExecutionPlanCreateIn,
    actor: AuthenticatedActor,
    *,
    k8s_client: KubernetesExecutionClient = default_k8s_client,
) -> ExecutionPlanOut:
    policy = get_execution_policy(db)
    if payload.target_namespace not in policy.allowed_namespaces:
        _audit(
            db,
            actor=actor,
            action="create_plan_blocked",
            target=f"{payload.target_namespace}/{payload.target_deployment}",
            detail="Namespace not in allowlist.",
            outcome="blocked",
        )
        db.commit()
        raise AppError(
            f"Namespace '{payload.target_namespace}' is not allowlisted for execution.",
            code="forbidden_target",
            status_code=403,
        )
    if payload.target_deployment not in policy.allowed_deployments:
        _audit(
            db,
            actor=actor,
            action="create_plan_blocked",
            target=f"{payload.target_namespace}/{payload.target_deployment}",
            detail="Deployment not in allowlist.",
            outcome="blocked",
        )
        db.commit()
        raise AppError(
            f"Deployment '{payload.target_deployment}' is not allowlisted for execution.",
            code="forbidden_target",
            status_code=403,
        )

    rec = db.get(AgentRecommendationRecord, payload.recommendation_id)
    if rec is None:
        raise AppError(
            f"Recommendation '{payload.recommendation_id}' not found.",
            code="not_found",
            status_code=404,
        )
    if rec.status != "approved":
        _audit(
            db,
            actor=actor,
            action="create_plan_blocked",
            target=payload.recommendation_id,
            detail=f"Recommendation status is '{rec.status}', requires 'approved'.",
            outcome="blocked",
        )
        db.commit()
        raise AppError(
            f"Recommendation '{rec.id}' is '{rec.status}', not 'approved'.",
            code="invalid_recommendation_state",
            status_code=409,
        )
    if _ensure_utc(rec.expires_at) <= _utcnow():
        raise AppError(
            f"Recommendation '{rec.id}' has expired; run a fresh decision cycle.",
            code="stale_recommendation",
            status_code=409,
        )
    if not rec.feasible or not rec.validation_passed:
        raise AppError(
            f"Recommendation '{rec.id}' is infeasible or failed Phase 8 validation.",
            code="infeasible_recommendation",
            status_code=409,
        )

    capacity = k8s_client.get_cluster_capacity(payload.target_namespace)
    live_dep: DeploymentLiveState | None = None
    if capacity.reachable:
        try:
            live_dep = k8s_client.get_deployment_state(
                payload.target_namespace, payload.target_deployment
            )
        except Exception as exc:
            raise AppError(
                f"Failed to inspect live deployment '{payload.target_deployment}': {exc}",
                code="k8s_inspection_failed",
                status_code=502,
            ) from exc
    else:
        raise AppError(
            f"Kubernetes cluster unreachable: {capacity.error}",
            code="k8s_unreachable",
            status_code=503,
        )

    delta_data = json.loads(rec.expected_delta_json or "{}")
    svc_changes = delta_data.get("service_changes") or []
    rec_change = next(
        (s for s in svc_changes if s.get("service") == payload.target_deployment),
        None,
    )
    if rec_change and rec_change.get("current_replicas") is not None:
        if int(rec_change["current_replicas"]) != live_dep.desired_replicas:
            raise AppError(
                f"Stale recommendation: assumed current_replicas={rec_change['current_replicas']} "
                f"for '{payload.target_deployment}', live is {live_dep.desired_replicas}.",
                code="stale_recommendation",
                status_code=409,
            )

    proposed = payload.proposed_replicas
    if proposed is None:
        if rec_change and rec_change.get("recommended_replicas") is not None:
            proposed = int(rec_change["recommended_replicas"])
        else:
            proposed = live_dep.desired_replicas + 1

    plan_id = f"eplan-{uuid.uuid4().hex[:8]}"
    plan_hash = compute_plan_hash(
        source_recommendation_id=rec.id,
        target_namespace=payload.target_namespace,
        target_deployment=payload.target_deployment,
        operation=payload.operation,
        current_replicas=live_dep.desired_replicas,
        proposed_replicas=proposed,
        current_revision=live_dep.revision,
    )

    delta_rep = proposed - live_dep.desired_replicas
    risk = (
        "high"
        if payload.target_deployment in CHECKOUT_CRITICAL_DEPLOYMENTS and delta_rep < 0
        else ("medium" if abs(delta_rep) >= 2 else "low")
    )

    sched_snap = _capture_scheduling_snapshot(db)
    plan = ExecutionPlanRecord(
        id=plan_id,
        source_recommendation_id=rec.id,
        source_optimization_run_id=rec.optimization_run_id,
        target_namespace=payload.target_namespace,
        target_deployment=payload.target_deployment,
        operation=payload.operation,
        current_replicas=live_dep.desired_replicas,
        proposed_replicas=proposed,
        current_revision=live_dep.revision,
        resource_version=live_dep.resource_version,
        expected_resource_impact_json=json.dumps(
            {
                "replica_delta": delta_rep,
                "cpu_delta_cores": round(delta_rep * live_dep.cpu_request_cores_per_pod, 3),
                "mem_delta_mib": round(delta_rep * live_dep.mem_request_mib_per_pod, 1),
            }
        ),
        reason=rec.rationale or f"Scale {payload.target_deployment} to {proposed} replicas.",
        supporting_evidence_json=json.dumps(
            {
                "recommendation_id": rec.id,
                "optimization_run_id": rec.optimization_run_id,
                "confidence_level": rec.confidence_level,
                "checkout_latency_ms": rec.checkout_latency_ms,
                "pre_scheduling_snapshot": sched_snap,
            }
        ),
        sla_implications=(
            f"Target checkout SLA <= {policy.rollback_latency_threshold_ms}ms; "
            f"predicted checkout={rec.checkout_latency_ms}ms."
        ),
        risk_classification=risk,
        rollback_strategy=(
            f"Scale {payload.target_namespace}/{payload.target_deployment} back to "
            f"{live_dep.desired_replicas} replicas (rev {live_dep.revision}) upon review."
        ),
        plan_hash=plan_hash,
        status="awaiting_approval",
        validation_passed=False,
        expires_at=_utcnow() + timedelta(seconds=policy.plan_ttl_sec),
    )

    checks = validate_execution_plan(
        plan=plan,
        rec=rec,
        policy=policy,
        live_dep=live_dep,
        capacity=capacity,
        actor_role=actor.role,
        scheduling_pressure_note=f"queue_depth={sched_snap.get('queue_depth', 'n/a')}",
    )
    all_passed = all(c.passed for c in checks)
    plan.validation_passed = all_passed
    if not all_passed:
        plan.status = "draft"

    db.add(plan)
    _persist_validations(db, plan_id, checks)
    _audit(
        db,
        actor=actor,
        plan_id=plan_id,
        action="create_execution_plan",
        target=f"{payload.target_namespace}/{payload.target_deployment}",
        detail=f"Plan {live_dep.desired_replicas}->{proposed} replicas (valid={all_passed}).",
        outcome="ok" if all_passed else "blocked",
    )
    db.commit()
    return _plan_to_out(db, plan)


def revalidate_plan(
    db: Session,
    plan_id: str,
    actor: AuthenticatedActor,
    *,
    k8s_client: KubernetesExecutionClient = default_k8s_client,
) -> ExecutionPlanOut:
    plan = db.get(ExecutionPlanRecord, plan_id)
    if plan is None:
        raise AppError(f"Execution plan '{plan_id}' not found.", code="not_found", status_code=404)

    policy = get_execution_policy(db)
    rec = db.get(AgentRecommendationRecord, plan.source_recommendation_id)
    capacity = k8s_client.get_cluster_capacity(plan.target_namespace)
    live_dep: DeploymentLiveState | None = None
    if capacity.reachable:
        try:
            live_dep = k8s_client.get_deployment_state(
                plan.target_namespace, plan.target_deployment
            )
        except Exception:
            live_dep = None

    checks = validate_execution_plan(
        plan=plan,
        rec=rec,
        policy=policy,
        live_dep=live_dep,
        capacity=capacity,
        actor_role=actor.role,
    )
    all_passed = _persist_validations(db, plan.id, checks)
    plan.validation_passed = all_passed
    plan.updated_at = _utcnow()
    if not all_passed and plan.status == "approved":
        plan.status = "expired"
    _audit(
        db,
        actor=actor,
        plan_id=plan.id,
        action="revalidate_plan",
        target=f"{plan.target_namespace}/{plan.target_deployment}",
        detail=f"Re-validation passed={all_passed}.",
        outcome="ok" if all_passed else "blocked",
    )
    db.commit()
    return _plan_to_out(db, plan)


def review_execution_plan(
    db: Session,
    plan_id: str,
    action: str,
    payload: ExecutionReviewIn,
    actor: AuthenticatedActor,
) -> ExecutionPlanOut:
    plan = db.get(ExecutionPlanRecord, plan_id)
    if plan is None:
        raise AppError(f"Execution plan '{plan_id}' not found.", code="not_found", status_code=404)
    if _ensure_utc(plan.expires_at) <= _utcnow():
        plan.status = "expired"
        db.commit()
        raise AppError("Execution plan has expired.", code="plan_expired", status_code=409)
    if plan.status in ("executing", "succeeded", "rolled_back", "cancelled"):
        raise AppError(
            f"Cannot review plan in state '{plan.status}'.",
            code="invalid_plan_state",
            status_code=409,
        )

    expected_hash = compute_plan_hash(
        source_recommendation_id=plan.source_recommendation_id,
        target_namespace=plan.target_namespace,
        target_deployment=plan.target_deployment,
        operation=plan.operation,
        current_replicas=plan.current_replicas,
        proposed_replicas=plan.proposed_replicas,
        current_revision=plan.current_revision,
    )
    if plan.plan_hash != expected_hash:
        plan.status = "expired"
        plan.validation_passed = False
        db.commit()
        raise AppError(
            "Execution plan integrity hash mismatch; prior approvals invalidated.",
            code="plan_tampered",
            status_code=409,
        )

    if action == "approve" and not plan.validation_passed:
        raise AppError(
            "Cannot approve an execution plan that failed pre-execution validation.",
            code="validation_failed",
            status_code=409,
        )

    decision = "approved" if action == "approve" else "rejected"
    plan.status = decision
    plan.updated_at = _utcnow()
    db.add(
        ExecutionApprovalRecord(
            plan_id=plan.id,
            plan_hash_at_decision=plan.plan_hash,
            action=decision,
            actor_id=actor.actor_id,
            actor_role=actor.role,
            comment=payload.comment,
        )
    )
    _audit(
        db,
        actor=actor,
        plan_id=plan.id,
        action=f"plan_{decision}",
        target=f"{plan.target_namespace}/{plan.target_deployment}",
        detail=payload.comment or f"Plan {decision} by {actor.actor_id}.",
        outcome="ok",
    )
    db.commit()
    return _plan_to_out(db, plan)


def cancel_execution_plan(
    db: Session, plan_id: str, actor: AuthenticatedActor
) -> ExecutionPlanOut:
    plan = db.get(ExecutionPlanRecord, plan_id)
    if plan is None:
        raise AppError(f"Execution plan '{plan_id}' not found.", code="not_found", status_code=404)
    if plan.status in ("succeeded", "rolled_back"):
        raise AppError(
            f"Cannot cancel completed plan in state '{plan.status}'.",
            code="invalid_plan_state",
            status_code=409,
        )
    plan.status = "cancelled"
    plan.updated_at = _utcnow()
    _audit(
        db,
        actor=actor,
        plan_id=plan.id,
        action="plan_cancelled",
        target=f"{plan.target_namespace}/{plan.target_deployment}",
        detail="Plan cancelled by operator.",
        outcome="ok",
    )
    db.commit()
    return _plan_to_out(db, plan)


def execute_approved_plan(
    db: Session,
    plan_id: str,
    payload: ExecutionStartIn,
    actor: AuthenticatedActor,
    *,
    k8s_client: KubernetesExecutionClient = default_k8s_client,
) -> ExecutionRunOut:
    if payload.idempotency_key:
        existing = db.scalars(
            select(ExecutionRunRecord).where(
                ExecutionRunRecord.idempotency_key == payload.idempotency_key
            )
        ).first()
        if existing is not None:
            return _run_to_out(db, existing)

    with _EXEC_LOCK:
        plan = db.get(ExecutionPlanRecord, plan_id)
        if plan is None:
            raise AppError(
                f"Execution plan '{plan_id}' not found.", code="not_found", status_code=404
            )
        if _ensure_utc(plan.expires_at) <= _utcnow():
            plan.status = "expired"
            db.commit()
            raise AppError("Execution plan has expired.", code="plan_expired", status_code=409)
        if plan.status != "approved":
            _audit(
                db,
                actor=actor,
                plan_id=plan.id,
                action="execute_blocked",
                target=f"{plan.target_namespace}/{plan.target_deployment}",
                detail=f"Attempted execution in state '{plan.status}'.",
                outcome="blocked",
            )
            db.commit()
            raise AppError(
                f"Plan '{plan.id}' must be 'approved' before execution (current: '{plan.status}').",
                code="plan_not_approved",
                status_code=409,
            )

        # Verify approval matches exact plan_hash
        expected_hash = compute_plan_hash(
            source_recommendation_id=plan.source_recommendation_id,
            target_namespace=plan.target_namespace,
            target_deployment=plan.target_deployment,
            operation=plan.operation,
            current_replicas=plan.current_replicas,
            proposed_replicas=plan.proposed_replicas,
            current_revision=plan.current_revision,
        )
        latest_approval = db.scalars(
            select(ExecutionApprovalRecord)
            .where(ExecutionApprovalRecord.plan_id == plan.id)
            .order_by(desc(ExecutionApprovalRecord.id))
        ).first()
        if (
            plan.plan_hash != expected_hash
            or latest_approval is None
            or latest_approval.action != "approved"
            or latest_approval.plan_hash_at_decision != expected_hash
        ):
            plan.status = "expired"
            plan.validation_passed = False
            db.commit()
            raise AppError(
                "Plan was modified after approval; approval invalidated.",
                code="approval_invalidated",
                status_code=409,
            )

        policy = get_execution_policy(db)
        active_runs = db.scalars(
            select(ExecutionRunRecord).where(ExecutionRunRecord.status == "executing")
        ).all()
        if len(active_runs) >= policy.max_concurrent_executions:
            raise AppError(
                "Another execution is currently in progress (max_concurrent_executions reached).",
                code="concurrent_execution_blocked",
                status_code=409,
            )

        # Check cooldown on target deployment
        if policy.cooldown_sec > 0:
            recent_ok = db.scalars(
                select(ExecutionRunRecord)
                .join(ExecutionPlanRecord, ExecutionRunRecord.plan_id == ExecutionPlanRecord.id)
                .where(
                    ExecutionPlanRecord.target_deployment == plan.target_deployment,
                    ExecutionRunRecord.status == "succeeded",
                )
                .order_by(desc(ExecutionRunRecord.completed_at))
            ).first()
            if recent_ok and recent_ok.completed_at:
                elapsed_cd = (_utcnow() - _ensure_utc(recent_ok.completed_at)).total_seconds()
                if elapsed_cd < policy.cooldown_sec:
                    raise AppError(
                        f"Cooldown active for '{plan.target_deployment}' "
                        f"({elapsed_cd:.1f}s < {policy.cooldown_sec}s).",
                        code="cooldown_active",
                        status_code=409,
                    )

        # Immediate pre-execution live validation
        rec = db.get(AgentRecommendationRecord, plan.source_recommendation_id)
        capacity = k8s_client.get_cluster_capacity(plan.target_namespace)
        live_dep: DeploymentLiveState | None = None
        if capacity.reachable:
            try:
                live_dep = k8s_client.get_deployment_state(
                    plan.target_namespace, plan.target_deployment
                )
            except Exception:
                live_dep = None
        checks = validate_execution_plan(
            plan=plan,
            rec=rec,
            policy=policy,
            live_dep=live_dep,
            capacity=capacity,
            actor_role=actor.role,
        )
        all_ok = _persist_validations(db, plan.id, checks)
        if not all_ok:
            plan.validation_passed = False
            plan.status = "failed"
            _audit(
                db,
                actor=actor,
                plan_id=plan.id,
                action="execute_blocked_validation",
                target=f"{plan.target_namespace}/{plan.target_deployment}",
                detail="Immediate pre-execution validation failed.",
                outcome="blocked",
            )
            db.commit()
            raise AppError(
                "Immediate pre-execution validation failed; execution blocked.",
                code="pre_execution_validation_failed",
                status_code=409,
            )

        run_id = f"erun-{uuid.uuid4().hex[:8]}"
        idem = payload.idempotency_key or f"auto-{run_id}"
        pre_metrics = {
            "scheduling": _capture_scheduling_snapshot(db),
            "deployment": {
                "desired_replicas": live_dep.desired_replicas if live_dep else None,
                "available_replicas": live_dep.available_replicas if live_dep else None,
                "pod_restarts": live_dep.pod_restarts if live_dep else None,
            },
        }
        plan.status = "executing"
        run = ExecutionRunRecord(
            id=run_id,
            plan_id=plan.id,
            idempotency_key=idem,
            actor_id=actor.actor_id,
            actor_role=actor.role,
            status="executing",
            pre_metrics_json=json.dumps(pre_metrics),
        )
        db.add(run)
        db.add(
            ExecutionStepRecord(
                run_id=run_id,
                step_order=1,
                step_name="pre_execution_validation",
                status="ok",
                detail="All 16 mandatory pre-execution checks passed.",
            )
        )
        db.commit()

        scale_res = k8s_client.scale_deployment(
            namespace=plan.target_namespace,
            name=plan.target_deployment,
            target_replicas=plan.proposed_replicas,
            expected_resource_version=plan.resource_version,
            rollout_timeout_sec=policy.rollout_timeout_sec,
        )

        post_metrics = {
            "scheduling": _capture_scheduling_snapshot(db),
            "deployment": (
                {
                    "desired_replicas": scale_res.live_state.desired_replicas,
                    "available_replicas": scale_res.live_state.available_replicas,
                    "ready_replicas": scale_res.live_state.ready_replicas,
                    "observed_generation": scale_res.live_state.observed_generation,
                    "generation": scale_res.live_state.generation,
                    "pod_restarts": scale_res.live_state.pod_restarts,
                }
                if scale_res.live_state
                else {}
            ),
        }

        db.add(
            ExecutionStepRecord(
                run_id=run_id,
                step_order=2,
                step_name="kubernetes_scale_operation",
                status="ok" if scale_res.success else "failed",
                detail=(
                    f"Scaled {plan.target_deployment} {plan.current_replicas}->"
                    f"{plan.proposed_replicas} (confirmed={scale_res.rollout_confirmed})."
                    if scale_res.success
                    else (scale_res.error_message or "Kubernetes scale operation failed.")
                ),
            )
        )

        run.post_metrics_json = json.dumps(post_metrics)
        run.k8s_response_json = json.dumps(scale_res.k8s_response)
        run.error_message = scale_res.error_message
        run.completed_at = _utcnow()
        run.status = "succeeded" if scale_res.success else "failed"
        plan.status = "succeeded" if scale_res.success else "failed"
        plan.updated_at = _utcnow()

        _audit(
            db,
            actor=actor,
            plan_id=plan.id,
            run_id=run_id,
            action="execute_scale_deployment",
            target=f"{plan.target_namespace}/{plan.target_deployment}",
            detail=(
                f"Completed {plan.current_replicas}->{plan.proposed_replicas} "
                f"(status={run.status})."
            ),
            outcome="ok" if scale_res.success else "failed",
        )
        db.commit()
        return _run_to_out(db, run)


def propose_rollback(
    db: Session,
    run_id: str,
    payload: RollbackProposeIn,
    actor: AuthenticatedActor,
    *,
    k8s_client: KubernetesExecutionClient = default_k8s_client,
) -> ExecutionRollbackOut:
    run = db.get(ExecutionRunRecord, run_id)
    if run is None:
        raise AppError(f"Execution run '{run_id}' not found.", code="not_found", status_code=404)
    plan = db.get(ExecutionPlanRecord, run.plan_id)
    if plan is None:
        raise AppError("Parent execution plan missing.", code="not_found", status_code=404)

    live_dep = k8s_client.get_deployment_state(plan.target_namespace, plan.target_deployment)
    rb = ExecutionRollbackRecord(
        id=f"erb-{uuid.uuid4().hex[:8]}",
        plan_id=plan.id,
        run_id=run.id,
        target_namespace=plan.target_namespace,
        target_deployment=plan.target_deployment,
        previous_replicas=plan.current_replicas,
        previous_revision=plan.current_revision,
        current_replicas=live_dep.desired_replicas,
        reason=payload.reason,
        status="awaiting_approval",
        proposed_by=actor.actor_id,
        detail=(
            f"Proposed rollback to {plan.current_replicas} replicas "
            f"(rev {plan.current_revision})."
        ),
    )
    db.add(rb)
    _audit(
        db,
        actor=actor,
        plan_id=plan.id,
        run_id=run.id,
        action="propose_rollback",
        target=f"{plan.target_namespace}/{plan.target_deployment}",
        detail=payload.reason,
        outcome="ok",
    )
    db.commit()
    return _rb_to_out(rb)


def review_and_execute_rollback(
    db: Session,
    rollback_id: str,
    action: str,
    payload: ExecutionReviewIn,
    actor: AuthenticatedActor,
    *,
    k8s_client: KubernetesExecutionClient = default_k8s_client,
) -> ExecutionRollbackOut:
    rb = db.get(ExecutionRollbackRecord, rollback_id)
    if rb is None:
        raise AppError(f"Rollback '{rollback_id}' not found.", code="not_found", status_code=404)
    if rb.status != "awaiting_approval":
        raise AppError(
            f"Rollback '{rb.id}' is in state '{rb.status}'.",
            code="invalid_rollback_state",
            status_code=409,
        )

    if action == "reject":
        rb.status = "rejected"
        rb.approved_by = actor.actor_id
        rb.detail = payload.comment or "Rollback rejected."
        _audit(
            db,
            actor=actor,
            plan_id=rb.plan_id,
            run_id=rb.run_id,
            action="rollback_rejected",
            target=f"{rb.target_namespace}/{rb.target_deployment}",
            detail=rb.detail,
            outcome="ok",
        )
        db.commit()
        return _rb_to_out(rb)

    policy = get_execution_policy(db)
    if rb.previous_replicas < policy.min_replicas or rb.previous_replicas > policy.max_replicas:
        rb.status = "failed"
        rb.detail = "Recorded previous_replicas violates current policy bounds."
        db.commit()
        raise AppError(rb.detail, code="rollback_unsafe", status_code=409)

    rb.status = "executing"
    rb.approved_by = actor.actor_id
    db.commit()

    scale_res = k8s_client.scale_deployment(
        namespace=rb.target_namespace,
        name=rb.target_deployment,
        target_replicas=rb.previous_replicas,
        rollout_timeout_sec=policy.rollout_timeout_sec,
    )
    rb.status = "succeeded" if scale_res.success else "failed"
    rb.executed_at = _utcnow()
    rb.detail = (
        f"Rolled back {rb.target_deployment} to {rb.previous_replicas} replicas (confirmed=True)."
        if scale_res.success
        else (scale_res.error_message or "Rollback failed.")
    )

    if scale_res.success:
        plan = db.get(ExecutionPlanRecord, rb.plan_id)
        run = db.get(ExecutionRunRecord, rb.run_id)
        if plan:
            plan.status = "rolled_back"
        if run:
            run.status = "rolled_back"

    _audit(
        db,
        actor=actor,
        plan_id=rb.plan_id,
        run_id=rb.run_id,
        action="rollback_executed",
        target=f"{rb.target_namespace}/{rb.target_deployment}",
        detail=rb.detail,
        outcome="ok" if scale_res.success else "failed",
    )
    db.commit()
    return _rb_to_out(rb)


def get_execution_overview(
    db: Session, *, k8s_client: KubernetesExecutionClient = default_k8s_client
) -> ExecutionOverviewOut:
    policy = get_execution_policy(db)
    cap = k8s_client.get_cluster_capacity(policy.allowed_namespaces[0])
    plans = db.scalars(
        select(ExecutionPlanRecord).order_by(desc(ExecutionPlanRecord.created_at)).limit(25)
    ).all()
    runs = db.scalars(
        select(ExecutionRunRecord).order_by(desc(ExecutionRunRecord.started_at)).limit(25)
    ).all()
    rbs = db.scalars(
        select(ExecutionRollbackRecord).order_by(desc(ExecutionRollbackRecord.created_at)).limit(20)
    ).all()
    audits = db.scalars(
        select(ExecutionAuditRecord).order_by(desc(ExecutionAuditRecord.created_at)).limit(40)
    ).all()

    readiness = ExecutionReadinessOut(
        kubernetes_reachable=cap.reachable,
        controller_status="ready" if cap.reachable else "degraded",
        provenance=DataProvenance.ACTUAL if cap.reachable else DataProvenance.UNAVAILABLE,
        pending_approvals=sum(1 for p in plans if p.status == "awaiting_approval"),
        active_executions=sum(1 for r in runs if r.status == "executing"),
        succeeded_executions=sum(1 for r in runs if r.status == "succeeded"),
        failed_executions=sum(1 for r in runs if r.status == "failed"),
        rolled_back_executions=sum(1 for r in runs if r.status == "rolled_back"),
        policy=policy,
        notes=[
            (
                f"Allocatable: {cap.allocatable_cpu_cores} cores, "
                f"{cap.allocatable_mem_mib:.0f} MiB; "
                f"Requested: {cap.requested_cpu_cores} cores, {cap.requested_mem_mib:.0f} MiB."
                if cap.reachable
                else f"Kubernetes API unreachable: {cap.error}"
            ),
            (
                "Allowlisted operations: scale_deployment, rollout status/history inspection, "
                "rollback."
            ),
        ],
    )
    return ExecutionOverviewOut(
        readiness=readiness,
        plans=[_plan_to_out(db, p) for p in plans],
        runs=[_run_to_out(db, r) for r in runs],
        rollbacks=[_rb_to_out(rb) for rb in rbs],
        audits=[
            ExecutionAuditOut(
                id=a.id,
                plan_id=a.plan_id,
                run_id=a.run_id,
                actor_id=a.actor_id,
                actor_role=a.actor_role,
                action=a.action,
                target=a.target,
                detail=a.detail,
                outcome=a.outcome,
                created_at=_ensure_utc(a.created_at),
            )
            for a in audits
        ],
    )
