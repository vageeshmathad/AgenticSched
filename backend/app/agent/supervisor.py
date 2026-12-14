"""Agentic AI Supervisor orchestrating Observation -> Planning -> Validation -> Review."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agent.llm_client import consult_llm_if_configured
from app.agent.observer import ObservationBundle, collect_and_assess
from app.agent.policies import ensure_default_policies, get_policy_for_scenario, list_policies
from app.agent.tools import execute_whitelisted_tool, sanitize_untrusted_text
from app.agent.validator import validate_candidate_recommendation
from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError, ValidationDomainError
from app.models.agent import (
    AgentDecisionRecord,
    AgentObservationRecord,
    AgentRecommendationRecord,
    AgentReviewRecord,
    AgentToolCallRecord,
)
from app.optimization.service import get_optimization_run
from app.schemas.agent import (
    AgentActivityItemOut,
    AgentDecisionDetailOut,
    AgentDecisionRunRequest,
    AgentOverviewOut,
    AgentRecommendationOut,
    AgentReviewRequest,
    AgentStatusSummaryOut,
    ObservationItemOut,
    ReviewRecordOut,
    ToolCallOut,
    ValidationCheckOut,
    WorkflowStepOut,
)
from app.schemas.common import DataProvenance
from app.services.settings_service import get_platform_settings
from app.services.system_service import record_audit_event


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def expire_stale_recommendations(db: Session) -> None:
    """Transition any awaiting_review/draft recommendations past TTL to expired."""
    now = datetime.now(UTC)
    open_recs = db.scalars(
        select(AgentRecommendationRecord).where(
            AgentRecommendationRecord.status.in_(["awaiting_review", "draft"])
        )
    ).all()
    changed = False
    for r in open_recs:
        if _ensure_utc(r.expires_at) < now:
            r.status = "expired"
            changed = True
    if changed:
        db.commit()


def _rec_to_out(db: Session, rec: AgentRecommendationRecord) -> AgentRecommendationOut:
    reviews = db.scalars(
        select(AgentReviewRecord)
        .where(AgentReviewRecord.recommendation_id == rec.id)
        .order_by(AgentReviewRecord.reviewed_at.asc())
    ).all()
    return AgentRecommendationOut(
        id=rec.id,
        decision_id=rec.decision_id,
        status=rec.status,  # type: ignore[arg-type]
        action_type=rec.action_type,
        optimization_run_id=rec.optimization_run_id,
        solution_key=rec.solution_key,
        feasible=rec.feasible,
        validation_passed=rec.validation_passed,
        confidence_level=rec.confidence_level,  # type: ignore[arg-type]
        checkout_latency_ms=rec.checkout_latency_ms,
        sla_violation_rate=rec.sla_violation_rate,
        total_replicas=rec.total_replicas,
        total_migrations=rec.total_migrations,
        expected_delta=json.loads(rec.expected_delta_json or "{}"),
        validation_results=[
            ValidationCheckOut(**v)
            for v in json.loads(rec.validation_results_json or "[]")
        ],
        uncertainty_notes=json.loads(rec.uncertainty_notes_json or "[]"),
        rationale=rec.rationale,
        proposal_only=rec.proposal_only,
        expires_at=_ensure_utc(rec.expires_at),
        created_at=_ensure_utc(rec.created_at),
        reviews=[
            ReviewRecordOut(
                id=rv.id,
                recommendation_id=rv.recommendation_id,
                action=rv.action,  # type: ignore[arg-type]
                reviewer_id=rv.reviewer_id,
                reviewer_role=rv.reviewer_role,
                comment=rv.comment,
                reviewed_at=_ensure_utc(rv.reviewed_at),
            )
            for rv in reviews
        ],
    )


def get_decision_detail(
    db: Session,
    decision_id: str,
    *,
    duplicate_reused: bool = False,
) -> AgentDecisionDetailOut:
    expire_stale_recommendations(db)
    dec = db.get(AgentDecisionRecord, decision_id)
    if dec is None:
        raise NotFoundError(f"Agent decision '{decision_id}' not found")

    obs_rows = db.scalars(
        select(AgentObservationRecord)
        .where(AgentObservationRecord.decision_id == decision_id)
        .order_by(AgentObservationRecord.id.asc())
    ).all()
    tool_rows = db.scalars(
        select(AgentToolCallRecord)
        .where(AgentToolCallRecord.decision_id == decision_id)
        .order_by(AgentToolCallRecord.step_order.asc())
    ).all()
    rec_row = db.scalars(
        select(AgentRecommendationRecord)
        .where(AgentRecommendationRecord.decision_id == decision_id)
        .limit(1)
    ).first()

    return AgentDecisionDetailOut(
        id=dec.id,
        idempotency_key=dec.idempotency_key,
        trigger=dec.trigger,
        scenario=dec.scenario,
        decision_mode=dec.decision_mode,  # type: ignore[arg-type]
        llm_provider=dec.llm_provider,
        llm_model=dec.llm_model,
        status=dec.status,
        situation_type=dec.situation_type,  # type: ignore[arg-type]
        severity=dec.severity,  # type: ignore[arg-type]
        confidence_level=dec.confidence_level,  # type: ignore[arg-type]
        affected_services=json.loads(dec.affected_services_json or "[]"),
        relevant_classes=json.loads(dec.relevant_classes_json or "[]"),
        workflow_steps=[
            WorkflowStepOut(**w) for w in json.loads(dec.workflow_steps_json or "[]")
        ],
        candidate_comparisons=json.loads(dec.candidate_comparisons_json or "[]"),
        warnings=json.loads(dec.warnings_json or "[]"),
        summary=dec.summary,
        explanation=dec.explanation,
        started_at=_ensure_utc(dec.started_at),
        completed_at=_ensure_utc(dec.completed_at) if dec.completed_at else None,
        observations=[
            ObservationItemOut(
                category=o.category,
                metric_key=o.metric_key,
                value=json.loads(o.value_json),
                unit=o.unit,
                source=o.source,
                provenance=DataProvenance(o.provenance),
                freshness_sec=o.freshness_sec,
                available=o.available,
                observed_at=_ensure_utc(o.observed_at),
            )
            for o in obs_rows
        ],
        tool_calls=[
            ToolCallOut(
                step_order=t.step_order,
                tool_name=t.tool_name,
                input_payload=json.loads(t.input_json or "{}"),
                output_payload=json.loads(t.output_json or "{}"),
                status=t.status,  # type: ignore[arg-type]
                duration_ms=t.duration_ms,
                error_message=t.error_message,
                called_at=_ensure_utc(t.called_at),
            )
            for t in tool_rows
        ],
        recommendation=_rec_to_out(db, rec_row) if rec_row else None,
        duplicate_reused=duplicate_reused,
    )


def run_decision_cycle(
    db: Session,
    req: AgentDecisionRunRequest,
) -> AgentDecisionDetailOut:
    """Execute complete Phase 8 inspectable supervisor workflow and persist evidence."""
    expire_stale_recommendations(db)
    ensure_default_policies(db)

    # Duplicate / idempotency protection
    if req.idempotency_key:
        existing = db.scalars(
            select(AgentDecisionRecord).where(
                AgentDecisionRecord.idempotency_key == req.idempotency_key
            )
        ).first()
        if existing is not None:
            return get_decision_detail(db, existing.id, duplicate_reused=True)

    platform_cfg = get_platform_settings(db)
    if platform_cfg.agent_mode == "disabled":
        raise ValidationDomainError(
            "Agentic AI Supervisor is disabled in Platform Settings.",
            details={"agent_mode": "disabled"},
        )

    policy = get_policy_for_scenario(db, req.scenario)
    decision_id = f"dec-{uuid.uuid4().hex[:8]}"
    workflow_steps: list[WorkflowStepOut] = []
    warnings: list[str] = []

    # Step 1 & 2: Observation Layer & Situation Assessment
    bundle: ObservationBundle = collect_and_assess(
        db, policy, req.scenario, source=req.source
    )
    assess = bundle.assessment
    workflow_steps.append(
        WorkflowStepOut(
            step="observation_and_assessment",
            status="completed",
            detail=(
                f"Situation='{assess.situation_type}', Confidence='{assess.confidence_level}', "
                f"Provenance='{assess.data_provenance.value}'."
            ),
        )
    )

    # Optional LLM consultation (deterministic fallback if unconfigured/failed)
    llm_res = consult_llm_if_configured(
        scenario=req.scenario,
        situation_type=assess.situation_type,
        evidence_level=assess.confidence_level,
        risks=assess.detected_risks,
        untrusted_note=req.untrusted_operator_note,
    )
    warnings.extend(llm_res.warnings)
    if llm_res.fallback_reason:
        warnings.append(llm_res.fallback_reason)
    decision_mode = "llm_assisted" if llm_res.used_llm else "deterministic_fallback"

    dec_rec = AgentDecisionRecord(
        id=decision_id,
        idempotency_key=req.idempotency_key,
        trigger=req.trigger,
        scenario=req.scenario,
        decision_mode=decision_mode,
        llm_provider=llm_res.provider,
        llm_model=llm_res.llm_model if hasattr(llm_res, "llm_model") else llm_res.model,
        status="running",
        situation_type=assess.situation_type,
        severity=assess.severity,
        confidence_level=assess.confidence_level,
        affected_services_json=json.dumps(assess.affected_services),
        relevant_classes_json=json.dumps(assess.relevant_classes),
    )
    db.add(dec_rec)

    for obs in assess.observations:
        db.add(
            AgentObservationRecord(
                decision_id=decision_id,
                category=obs.category,
                metric_key=obs.metric_key,
                value_json=json.dumps(obs.value),
                unit=obs.unit,
                source=obs.source,
                provenance=obs.provenance.value,
                freshness_sec=obs.freshness_sec,
                available=obs.available,
                observed_at=obs.observed_at,
            )
        )
    db.commit()

    # Step 3: Policy-Driven Planning
    planned_tools: list[tuple[str, dict]] = [
        ("get_cluster_status", {}),
        ("get_node_metrics", {}),
        ("get_service_chain_metrics", {}),
        ("get_forecast", {}),
        ("get_interference_analysis", {}),
    ]
    should_optimize = assess.confidence_level != "insufficient_evidence"
    workflow_steps.append(
        WorkflowStepOut(
            step="planning_and_tool_selection",
            status="completed",
            detail=(
                f"Policy '{req.scenario}' ({decision_mode}): planned diagnostic tools"
                + (
                    " + multi-objective optimization."
                    if should_optimize
                    else " (optimization skipped due to insufficient evidence)."
                )
            ),
        )
    )

    step_idx = 1
    for t_name, t_args in planned_tools:
        execute_whitelisted_tool(
            db,
            decision_id=decision_id,
            step_order=step_idx,
            tool_name=t_name,
            raw_args=t_args,
        )
        step_idx += 1

    # Check if cancelled mid-cycle
    db.refresh(dec_rec)
    if dec_rec.cancel_requested:
        dec_rec.status = "cancelled"
        dec_rec.completed_at = datetime.now(UTC)
        dec_rec.summary = "Decision cycle cancelled by operator request."
        dec_rec.workflow_steps_json = json.dumps([w.model_dump() for w in workflow_steps])
        db.commit()
        return get_decision_detail(db, decision_id)

    # Step 4 & 5: Execute Optimization + Compare Candidates + Deterministic Validation
    opt_run = None
    comparisons: list[dict] = []
    if should_optimize:
        opt_tool = execute_whitelisted_tool(
            db,
            decision_id=decision_id,
            step_order=step_idx,
            tool_name="run_optimization",
            raw_args={
                "scenario": req.scenario,
                "source": req.source,
                "seed": req.seed,
                "population_size": 24,
                "generations": 16,
                "migration_budget": policy.max_migrations,
            },
        )
        step_idx += 1
        opt_run_id = opt_tool.output_payload.get("run_id")
        if opt_run_id:
            opt_run = get_optimization_run(db, str(opt_run_id))
            comp_tool = execute_whitelisted_tool(
                db,
                decision_id=decision_id,
                step_order=step_idx,
                tool_name="compare_scheduling_candidates",
                raw_args={"run_id": opt_run.id},
            )
            step_idx += 1
            comparisons = list(comp_tool.output_payload.get("baselines", []))

    workflow_steps.append(
        WorkflowStepOut(
            step="tool_execution_and_optimization",
            status="completed" if opt_run else "skipped",
            detail=(
                f"Optimization run '{opt_run.id}' feasible={opt_run.feasible} "
                f"({opt_run.pareto_count} Pareto pts)."
                if opt_run
                else "Optimization skipped due to insufficient live evidence."
            ),
        )
    )

    val_passed, val_checks = validate_candidate_recommendation(
        opt_run,
        policy=policy,
        confidence=assess.confidence_level,
        expected_provenance=assess.data_provenance,
        checkout_sla_ms=float(platform_cfg.checkout_sla_ms),
    )
    workflow_steps.append(
        WorkflowStepOut(
            step="recommendation_validation",
            status="completed" if val_passed else "failed",
            detail=(
                f"Passed {sum(1 for c in val_checks if c.passed)}/"
                f"{len(val_checks)} deterministic guardrails."
            ),
        )
    )

    # Supersede older awaiting_review recommendations when publishing a new valid one
    if val_passed and opt_run and opt_run.selected_recommendation:
        prior_open = db.scalars(
            select(AgentRecommendationRecord).where(
                AgentRecommendationRecord.status == "awaiting_review"
            )
        ).all()
        for prev in prior_open:
            prev.status = "superseded"

    rec_id = f"rec-{uuid.uuid4().hex[:8]}"
    sel = opt_run.selected_recommendation if (opt_run and opt_run.selected_recommendation) else None

    if assess.confidence_level == "insufficient_evidence":
        action_type = "withheld_insufficient_evidence"
        rec_status = "draft"
        dec_status = "insufficient_evidence"
    elif not opt_run or not opt_run.feasible or sel is None:
        action_type = "withheld_infeasible"
        rec_status = "draft"
        dec_status = "infeasible"
    elif not val_passed:
        action_type = "withheld_validation_failed"
        rec_status = "draft"
        dec_status = "completed"
    else:
        action_type = (
            "maintain"
            if sel.total_migrations == 0
            and all(sa.replica_delta == 0 for sa in sel.service_allocations)
            else (
                "protect_checkout"
                if req.scenario in ("flash_sale", "high_priority_burst")
                else "reduce_interference"
                if req.scenario == "noisy_neighbour"
                else "scale_and_rebalance"
            )
        )
        rec_status = "awaiting_review"
        dec_status = "completed"

    expected_delta: dict = {}
    if sel:
        scale_delta_total = sum(abs(sa.replica_delta) for sa in sel.service_allocations)
        reassigned = max(0, sel.total_migrations - ((scale_delta_total + 1) // 2))
        expected_delta = {
            "replica_scale_delta": scale_delta_total,
            "proposed_node_reassignments": reassigned,
            "executed_k8s_migrations": 0,
            "service_changes": [
                {
                    "service": sa.service,
                    "current_replicas": sa.current_replicas,
                    "recommended_replicas": sa.recommended_replicas,
                    "delta": sa.replica_delta,
                    "node_distribution": sa.node_distribution,
                }
                for sa in sel.service_allocations
                if sa.replica_delta != 0 or sa.node_distribution
            ],
            "chain_latencies_ms": sel.chain_latencies_ms,
        }

    uncertainty_notes = list(assess.evidence_reasons)
    if opt_run:
        uncertainty_notes.extend(opt_run.warnings)
    if req.untrusted_operator_note:
        safe_op_note = sanitize_untrusted_text(req.untrusted_operator_note)
        uncertainty_notes.append(f"Operator context note (sanitized): {safe_op_note}")

    rationale = (
        llm_res.structured_output.tradeoff_explanation
        if (llm_res.used_llm and llm_res.structured_output and val_passed)
        else (
            sel.selection_rationale
            if (sel and sel.selection_rationale and val_passed)
            else f"Recommendation withheld ({action_type}): "
            + "; ".join(c.detail for c in val_checks if not c.passed)
        )
    )

    expires_at = datetime.now(UTC) + timedelta(seconds=policy.recommendation_ttl_sec)
    rec_entity = AgentRecommendationRecord(
        id=rec_id,
        decision_id=decision_id,
        status=rec_status,
        action_type=action_type,
        optimization_run_id=opt_run.id if opt_run else None,
        solution_key=sel.solution_key if sel else None,
        feasible=bool(opt_run and opt_run.feasible),
        validation_passed=val_passed,
        confidence_level=assess.confidence_level,
        checkout_latency_ms=sel.checkout_latency_ms if sel else None,
        sla_violation_rate=sel.sla_violation_rate if sel else None,
        total_replicas=sel.total_replicas if sel else None,
        total_migrations=sel.total_migrations if sel else None,
        expected_delta_json=json.dumps(expected_delta),
        validation_results_json=json.dumps([c.model_dump() for c in val_checks]),
        uncertainty_notes_json=json.dumps(uncertainty_notes),
        rationale=rationale,
        proposal_only=True,
        expires_at=expires_at,
    )
    db.add(rec_entity)

    summary = (
        f"[{decision_mode}] Situation={assess.situation_type} ({assess.confidence_level}) -> "
        f"{action_type} (status={rec_status}, proposal-only)."
    )
    explanation = (
        f"Policy '{req.scenario}': {policy.policy_summary} "
        f"Risks: {'; '.join(assess.detected_risks)}. {rationale}"
    )

    dec_rec.status = dec_status
    dec_rec.workflow_steps_json = json.dumps([w.model_dump() for w in workflow_steps])
    dec_rec.candidate_comparisons_json = json.dumps(comparisons)
    dec_rec.warnings_json = json.dumps(warnings)
    dec_rec.summary = summary
    dec_rec.explanation = explanation
    dec_rec.completed_at = datetime.now(UTC)

    record_audit_event(
        db=db,
        event_type="agent_decision",
        source="agentic_supervisor",
        severity=assess.severity,
        message=summary,
    )
    db.commit()
    return get_decision_detail(db, decision_id)


def review_recommendation(
    db: Session,
    *,
    recommendation_id: str,
    action: str,  # approved | rejected
    reviewer_id: str,
    reviewer_role: str,
    payload: AgentReviewRequest,
) -> AgentRecommendationOut:
    """Human-in-the-loop approval/rejection (does NOT mutate Kubernetes)."""
    if reviewer_role.lower() not in ("operator", "admin"):
        raise AppError(
            message=f"Role '{reviewer_role}' is unauthorized to {action} recommendations.",
            code="forbidden",
            status_code=403,
        )

    expire_stale_recommendations(db)
    rec = db.get(AgentRecommendationRecord, recommendation_id)
    if rec is None:
        raise NotFoundError(f"Recommendation '{recommendation_id}' not found")

    if rec.status == "expired":
        raise ValidationDomainError(
            "Expired recommendation cannot be reviewed; run a fresh decision cycle.",
            details={"status": rec.status},
        )
    if rec.status != "awaiting_review":
        raise ValidationDomainError(
            f"Recommendation in status '{rec.status}' cannot be {action}; only 'awaiting_review' "
            "validated proposals may be approved or rejected.",
            details={"status": rec.status},
        )
    if action == "approved" and (not rec.feasible or not rec.validation_passed):
        raise ValidationDomainError(
            "Infeasible or unvalidated recommendation can never be approved.",
            details={"feasible": rec.feasible, "validation_passed": rec.validation_passed},
        )

    rec.status = action
    db.add(
        AgentReviewRecord(
            recommendation_id=rec.id,
            decision_id=rec.decision_id,
            action=action,
            reviewer_id=sanitize_untrusted_text(reviewer_id) or "operator",
            reviewer_role=reviewer_role.lower(),
            comment=sanitize_untrusted_text(payload.comment) if payload.comment else None,
        )
    )
    record_audit_event(
        db=db,
        event_type=f"recommendation_{action}",
        source="human_review",
        severity="info",
        message=(
            f"Recommendation '{rec.id}' {action} by {reviewer_role}:{reviewer_id} "
            "(proposal-only; no Kubernetes mutation)."
        ),
    )
    db.commit()
    return _rec_to_out(db, rec)


def cancel_decision(db: Session, decision_id: str) -> AgentDecisionDetailOut:
    dec = db.get(AgentDecisionRecord, decision_id)
    if dec is None:
        raise NotFoundError(f"Decision '{decision_id}' not found")
    if dec.status == "running":
        dec.cancel_requested = True
        dec.status = "cancelled"
        dec.completed_at = datetime.now(UTC)
        db.commit()
    return get_decision_detail(db, decision_id)


def get_agent_overview(db: Session) -> AgentOverviewOut:
    expire_stale_recommendations(db)
    ensure_default_policies(db)
    settings = get_settings()
    platform = get_platform_settings(db)

    policy = get_policy_for_scenario(db, "steady")
    live_bundle = collect_and_assess(db, policy, "steady", source="auto")

    dec_rows = db.scalars(
        select(AgentDecisionRecord).order_by(desc(AgentDecisionRecord.started_at)).limit(15)
    ).all()
    history = [get_decision_detail(db, d.id) for d in dec_rows]

    rec_rows = db.scalars(
        select(AgentRecommendationRecord)
        .order_by(desc(AgentRecommendationRecord.created_at))
        .limit(20)
    ).all()
    recommendations = [_rec_to_out(db, r) for r in rec_rows]
    pending_count = sum(1 for r in recommendations if r.status == "awaiting_review")

    latest_dec = history[0] if history else None
    llm_ok = settings.llm_provider != "rule_fallback" and settings.llm_key_configured
    dec_mode = "llm_assisted" if llm_ok else "deterministic_fallback"

    timeline: list[AgentActivityItemOut] = []
    for d in history[:8]:
        timeline.append(
            AgentActivityItemOut(
                timestamp=d.started_at,
                event_type="decision_cycle",
                decision_id=d.id,
                status=d.status,
                detail=d.summary,
            )
        )
        for tc in d.tool_calls:
            timeline.append(
                AgentActivityItemOut(
                    timestamp=tc.called_at,
                    event_type=f"tool:{tc.tool_name}",
                    decision_id=d.id,
                    status=tc.status,
                    detail=tc.error_message or f"Completed in {tc.duration_ms}ms",
                )
            )
    timeline.sort(key=lambda item: item.timestamp, reverse=True)

    status_summary = AgentStatusSummaryOut(
        status="disabled" if platform.agent_mode == "disabled" else "active",
        agent_mode=platform.agent_mode,
        decision_mode=dec_mode,  # type: ignore[arg-type]
        llm_provider=settings.llm_provider,
        llm_key_configured=settings.llm_key_configured,
        llm_operational=llm_ok,
        fallback_active=not llm_ok,
        autonomous_execution_enabled=False,
        latest_decision_id=latest_dec.id if latest_dec else None,
        latest_situation=(
            latest_dec.situation_type
            if latest_dec
            else live_bundle.assessment.situation_type
        ),
        pending_recommendations_count=pending_count,
        latest_confidence=(
            latest_dec.confidence_level
            if latest_dec
            else live_bundle.assessment.confidence_level
        ),
        message=(
            "Phase 8 Agentic AI Supervisor active in deterministic fallback mode (proposal-only)."
            if not llm_ok
            else f"Phase 8 Agentic AI Supervisor active with '{settings.llm_provider}' LLM."
        ),
    )

    return AgentOverviewOut(
        supervisor=status_summary,
        current_assessment=live_bundle.assessment,
        latest_decision=latest_dec,
        recommendations=recommendations,
        decision_history=history,
        policies=list_policies(db),
        activity_timeline=timeline[:30],
    )
