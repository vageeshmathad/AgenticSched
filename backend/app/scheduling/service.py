"""Orchestration, Phase 5-8 integration, and persistence for Request-Level Scheduling."""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.forecasting.service import get_latest_class_forecasts
from app.interference.service import get_interference_overview
from app.models.platform import PlatformSettingRecord
from app.models.scheduling import (
    SchedulingDecisionRecord,
    SchedulingExperimentRecord,
    SchedulingMetricRecord,
    SchedulingQueueSnapshotRecord,
    SchedulingRequestRecord,
)
from app.scheduling.classifier import ROUTE_SPECS, classify_request
from app.scheduling.experiments import aggregate_repeated_metrics, run_seeded_policy_simulation
from app.scheduling.policies import QueuedEnvelope, SchedulerContextSignals
from app.scheduling.queue_manager import queue_manager
from app.scheduling.tracer import execute_service_chain
from app.schemas.common import DataProvenance
from app.schemas.scheduling import (
    RequestClassMetricOut,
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

POLICY_SETTINGS_KEY = "scheduling_policy_config"


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def get_policy_config(db: Session) -> SchedulingPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, POLICY_SETTINGS_KEY)
    if rec is None:
        cfg = SchedulingPolicyConfigOut()
        db.add(PlatformSettingRecord(key=POLICY_SETTINGS_KEY, value_json=cfg.model_dump_json()))
        db.commit()
        return cfg
    return SchedulingPolicyConfigOut.model_validate_json(rec.value_json)


def update_policy_config(
    db: Session, payload: SchedulingPolicyConfigOut
) -> SchedulingPolicyConfigOut:
    rec = db.get(PlatformSettingRecord, POLICY_SETTINGS_KEY)
    serialized = payload.model_dump_json()
    if rec is None:
        db.add(PlatformSettingRecord(key=POLICY_SETTINGS_KEY, value_json=serialized))
    else:
        rec.value_json = serialized
    db.commit()
    return payload


_SIGNAL_CACHE_LOCK = threading.Lock()
_SIGNAL_CACHE_TS = 0.0
_SIGNAL_CACHE_VAL = SchedulerContextSignals()


def _gather_phase5_to_8_signals(db: Session, *, ttl_sec: float = 10.0) -> SchedulerContextSignals:
    """Gather measured interference & forecast context with TTL cache and explicit freshness."""
    global _SIGNAL_CACHE_TS, _SIGNAL_CACHE_VAL
    now = time.monotonic()
    with _SIGNAL_CACHE_LOCK:
        if _SIGNAL_CACHE_TS > 0.0 and (now - _SIGNAL_CACHE_TS) < ttl_sec:
            age = round(now - _SIGNAL_CACHE_TS, 3)
            return SchedulerContextSignals(
                interference_penalty=_SIGNAL_CACHE_VAL.interference_penalty,
                forecast_pressure_ratio=_SIGNAL_CACHE_VAL.forecast_pressure_ratio,
                unhealthy_services=set(_SIGNAL_CACHE_VAL.unhealthy_services),
                recommended_checkout_boost=_SIGNAL_CACHE_VAL.recommended_checkout_boost,
                collected_at=_SIGNAL_CACHE_VAL.collected_at,
                cached=True,
                cache_age_sec=age,
            )

    sig = SchedulerContextSignals(collected_at=datetime.now(UTC), cached=False, cache_age_sec=0.0)
    try:
        intf = get_interference_overview(db)
        measured = [
            c.online_s_ab if c.online_s_ab is not None else c.offline_s_ab
            for c in intf.matrix.cells
            if (c.online_s_ab is not None or c.offline_s_ab is not None)
        ]
        if measured:
            sig.interference_penalty = max(0.0, float(max(measured)))
    except Exception:
        pass

    try:
        fc = get_latest_class_forecasts(db)
        chk = next((f for f in fc if f.request_class == "checkout"), None)
        if chk and chk.peak_predicted_rps is not None:
            sig.forecast_pressure_ratio = max(1.0, chk.peak_predicted_rps / 6.0)
    except Exception:
        pass

    with _SIGNAL_CACHE_LOCK:
        _SIGNAL_CACHE_TS = now
        _SIGNAL_CACHE_VAL = sig
    return sig


def _req_to_out(
    rec: SchedulingRequestRecord, *, duplicate_reused: bool = False
) -> SchedulingRequestOut:
    return SchedulingRequestOut(
        id=rec.id,
        idempotency_key=rec.idempotency_key,
        route_path=rec.route_path,
        request_class=rec.request_class,  # type: ignore[arg-type]
        chain_id=rec.chain_id,
        policy_used=rec.policy_used,  # type: ignore[arg-type]
        priority=rec.priority,
        spoofing_detected=rec.spoofing_detected,
        queue_name=rec.queue_name,
        retry_count=rec.retry_count,
        estimated_cpu_cost=rec.estimated_cpu_cost,
        status=rec.status,
        rejection_reason=rec.rejection_reason,
        queue_wait_ms=rec.queue_wait_ms,
        service_exec_ms=rec.service_exec_ms,
        end_to_end_ms=rec.end_to_end_ms,
        target_sla_ms=rec.target_sla_ms,
        sla_met=rec.sla_met,
        provenance=DataProvenance(rec.provenance),
        trace=[TraceSpanOut(**t) for t in json.loads(rec.trace_json or "[]")],
        arrived_at=_ensure_utc(rec.arrived_at),
        deadline_at=_ensure_utc(rec.deadline_at),
        completed_at=_ensure_utc(rec.completed_at) if rec.completed_at else None,
        duplicate_reused=duplicate_reused,
    )


def submit_and_schedule_request(
    db: Session,
    payload: RequestSubmitIn,
    *,
    header_priority: str | None = None,
    header_class: str | None = None,
) -> SchedulingRequestOut:
    """Classify request server-side, admit/queue with backpressure, dispatch DAG, and trace."""
    if payload.idempotency_key:
        existing = db.scalars(
            select(SchedulingRequestRecord).where(
                SchedulingRequestRecord.idempotency_key == payload.idempotency_key
            )
        ).first()
        if existing is not None:
            return _req_to_out(existing, duplicate_reused=True)

    # Refresh cached Phase 5-8 signals prior to request arrival timestamping
    signals = _gather_phase5_to_8_signals(db)
    cfg = get_policy_config(db)
    cls_ctx = classify_request(
        route_path=payload.route_path,
        deadline_ms=payload.deadline_ms,
        claimed_priority=payload.claimed_priority,
        claimed_class=payload.claimed_class,
        header_claimed_priority=header_priority,
        header_claimed_class=header_class,
    )

    req_id = f"req-{uuid.uuid4().hex[:8]}"
    if payload.idempotency_key:
        claimed = queue_manager.check_and_register_idempotency(payload.idempotency_key, req_id)
        if claimed is not None and claimed != req_id:
            existing = db.get(SchedulingRequestRecord, claimed)
            if existing is not None:
                return _req_to_out(existing, duplicate_reused=True)

    now_ms = cls_ctx.arrived_at.timestamp() * 1000.0
    deadline_ms = cls_ctx.deadline_at.timestamp() * 1000.0
    env = QueuedEnvelope(
        request_id=req_id,
        seq=0,
        request_class=cls_ctx.request_class,
        priority=cls_ctx.priority,
        arrived_ms=now_ms,
        deadline_ms=deadline_ms,
        target_sla_ms=cls_ctx.target_sla_ms,
        est_cpu=cls_ctx.est_cpu,
        retry_count=payload.retry_count,
    )

    adm = queue_manager.enqueue(env, config=cfg)
    if not adm.admitted:
        rec = SchedulingRequestRecord(
            id=req_id,
            idempotency_key=payload.idempotency_key,
            route_path=cls_ctx.route_path,
            request_class=cls_ctx.request_class,
            chain_id=cls_ctx.chain_id,
            policy_used=cfg.active_policy,
            priority=cls_ctx.priority,
            spoofing_detected=cls_ctx.spoofing_detected,
            queue_name=cls_ctx.queue_name,
            retry_count=payload.retry_count,
            estimated_cpu_cost=cls_ctx.est_cpu,
            status=adm.status,
            rejection_reason=adm.reason,
            target_sla_ms=cls_ctx.target_sla_ms,
            sla_met=False,
            provenance=(
                DataProvenance.ACTUAL.value
                if payload.execution_mode == "live_gateway"
                else DataProvenance.SIMULATED.value
            ),
            arrived_at=cls_ctx.arrived_at,
            deadline_at=cls_ctx.deadline_at,
            completed_at=datetime.now(UTC),
        )
        db.add(rec)
        db.add(
            SchedulingDecisionRecord(
                request_id=req_id,
                request_class=cls_ctx.request_class,
                policy=cfg.active_policy,
                decision="defer" if adm.status == "deferred" else "reject_overload",
                score=float(cls_ctx.priority),
                queue_depth_at_decision=adm.queue_depth,
                reason=adm.reason,
            )
        )
        db.commit()
        return _req_to_out(rec)

    # Dispatch caller's eligible request via active scheduling policy without dropping peers
    target_env, expired_items, score, reason = queue_manager.dispatch_for_caller(
        req_id, config=cfg, signals=signals
    )

    for exp in expired_items:
        exp_rec = db.get(SchedulingRequestRecord, exp.request_id)
        if exp_rec is not None:
            exp_rec.status = "expired"
            exp_rec.rejection_reason = "Deadline expired while waiting in queue."
            exp_rec.completed_at = datetime.now(UTC)

    if target_env is None:
        rec = SchedulingRequestRecord(
            id=req_id,
            idempotency_key=payload.idempotency_key,
            route_path=cls_ctx.route_path,
            request_class=cls_ctx.request_class,
            chain_id=cls_ctx.chain_id,
            policy_used=cfg.active_policy,
            priority=cls_ctx.priority,
            spoofing_detected=cls_ctx.spoofing_detected,
            queue_name=cls_ctx.queue_name,
            retry_count=payload.retry_count,
            estimated_cpu_cost=cls_ctx.est_cpu,
            status="expired",
            rejection_reason="Deadline expired while waiting in queue.",
            target_sla_ms=cls_ctx.target_sla_ms,
            sla_met=False,
            provenance=(
                DataProvenance.ACTUAL.value
                if payload.execution_mode == "live_gateway"
                else DataProvenance.SIMULATED.value
            ),
            arrived_at=cls_ctx.arrived_at,
            deadline_at=cls_ctx.deadline_at,
            completed_at=datetime.now(UTC),
        )
        db.add(rec)
        db.commit()
        return _req_to_out(rec)

    queue_wait_ms = round(max(0.0, time.time() * 1000.0 - target_env.arrived_ms), 2)
    exec_res = execute_service_chain(
        request_id=req_id,
        request_class=cls_ctx.request_class,
        chain_id=cls_ctx.chain_id,
        execution_mode=payload.execution_mode,
        gateway_url=get_settings().gateway_url,
        request_payload=payload.payload,
    )
    e2e_ms = round(queue_wait_ms + exec_res.service_exec_ms, 2)
    if exec_res.success:
        final_status = "completed"
        fail_reason = None
    elif exec_res.failure_category == "timeout":
        final_status = "timeout"
        fail_reason = f"[timeout] {exec_res.error_message}"
    else:
        final_status = "failed"
        cat = exec_res.failure_category or "other"
        fail_reason = f"[{cat}] {exec_res.error_message}"

    rec = SchedulingRequestRecord(
        id=req_id,
        idempotency_key=payload.idempotency_key,
        route_path=cls_ctx.route_path,
        request_class=cls_ctx.request_class,
        chain_id=cls_ctx.chain_id,
        policy_used=cfg.active_policy,
        priority=cls_ctx.priority,
        spoofing_detected=cls_ctx.spoofing_detected,
        queue_name=cls_ctx.queue_name,
        retry_count=payload.retry_count,
        estimated_cpu_cost=cls_ctx.est_cpu,
        status=final_status,
        rejection_reason=fail_reason,
        queue_wait_ms=queue_wait_ms,
        service_exec_ms=exec_res.service_exec_ms,
        end_to_end_ms=e2e_ms,
        target_sla_ms=cls_ctx.target_sla_ms,
        sla_met=(exec_res.success and e2e_ms <= cls_ctx.target_sla_ms),
        provenance=exec_res.provenance.value,
        trace_json=json.dumps([s.model_dump() for s in exec_res.spans]),
        arrived_at=cls_ctx.arrived_at,
        deadline_at=cls_ctx.deadline_at,
        completed_at=datetime.now(UTC),
    )
    db.add(rec)
    db.add(
        SchedulingDecisionRecord(
            request_id=req_id,
            request_class=cls_ctx.request_class,
            policy=cfg.active_policy,
            decision="admit_dispatch",
            score=score,
            queue_depth_at_decision=adm.queue_depth,
            reason=reason,
        )
    )
    q_snap = queue_manager.snapshot(cfg)
    db.add(
        SchedulingQueueSnapshotRecord(
            queue_backend=q_snap.queue_backend,
            total_depth=q_snap.total_depth,
            max_capacity=q_snap.max_capacity,
            overload_active=q_snap.overload_active,
            per_class_depth_json=json.dumps(q_snap.per_class_depth),
        )
    )
    db.commit()
    return _req_to_out(rec)


def get_request_detail(db: Session, request_id: str) -> SchedulingRequestOut:
    rec = db.get(SchedulingRequestRecord, request_id)
    if rec is None:
        raise NotFoundError(f"Scheduled request '{request_id}' not found")
    return _req_to_out(rec)


def cancel_scheduled_request(db: Session, request_id: str) -> SchedulingRequestOut:
    queue_manager.cancel_request(request_id)
    rec = db.get(SchedulingRequestRecord, request_id)
    if rec is None:
        raise NotFoundError(f"Scheduled request '{request_id}' not found")
    if rec.status in ("queued", "deferred"):
        rec.status = "cancelled"
        rec.rejection_reason = "Cancelled by operator."
        rec.completed_at = datetime.now(UTC)
        db.commit()
    return _req_to_out(rec)


def run_scheduling_experiment(
    db: Session, payload: SchedulingExperimentRunIn
) -> SchedulingExperimentOut:
    cfg = get_policy_config(db)
    signals = _gather_phase5_to_8_signals(db)
    exp_id = f"sexp-{uuid.uuid4().hex[:8]}"
    exp_rec = SchedulingExperimentRecord(
        id=exp_id,
        scenario=payload.scenario,
        policy=",".join(payload.policies),
        seed=payload.seed,
        repeat_seeds=payload.repeat_seeds,
        request_count=payload.request_count,
        concurrency=payload.concurrency,
        provenance=DataProvenance.SYNTHETIC.value,
        status="completed",
        config_json=payload.model_dump_json(),
    )
    db.add(exp_rec)

    metrics_out: list[SchedulingMetricOut] = []
    for pol in payload.policies:
        seed_runs = [
            run_seeded_policy_simulation(
                experiment_id=exp_id,
                scenario=payload.scenario,
                policy=pol,
                config=cfg,
                request_count=payload.request_count,
                concurrency=payload.concurrency,
                seed=payload.seed + s_idx,
                signals=signals,
            )
            for s_idx in range(payload.repeat_seeds)
        ]
        agg = aggregate_repeated_metrics(seed_runs)
        metrics_out.append(agg)
        db.add(
            SchedulingMetricRecord(
                experiment_id=exp_id,
                scenario=payload.scenario,
                policy=pol,
                mean_latency_ms=agg.mean_latency_ms,
                p95_latency_ms=agg.p95_latency_ms,
                p99_latency_ms=agg.p99_latency_ms,
                mean_queue_wait_ms=agg.mean_queue_wait_ms,
                throughput_rps=agg.throughput_rps,
                failure_rate=agg.failure_rate,
                timeout_rate=agg.timeout_rate,
                admission_rejection_rate=agg.admission_rejection_rate,
                checkout_success_rate=agg.checkout_success_rate,
                checkout_sla_violation_rate=agg.checkout_sla_violation_rate,
                priority_satisfaction=agg.priority_satisfaction,
                background_completion_rate=agg.background_completion_rate,
                starvation_incidents=agg.starvation_incidents,
                jains_fairness_index=agg.jains_fairness_index,
                scheduling_overhead_ms=agg.scheduling_overhead_ms,
                per_class_json=json.dumps(agg.per_class),
                std_summary_json=json.dumps(agg.std_summary),
            )
        )
    db.commit()
    return SchedulingExperimentOut(
        id=exp_id,
        scenario=payload.scenario,
        policy=exp_rec.policy,
        seed=payload.seed,
        repeat_seeds=payload.repeat_seeds,
        request_count=payload.request_count,
        concurrency=payload.concurrency,
        provenance=DataProvenance.SYNTHETIC,
        status="completed",
        created_at=_ensure_utc(exp_rec.created_at),
        metrics=metrics_out,
    )


def _exp_to_out(db: Session, rec: SchedulingExperimentRecord) -> SchedulingExperimentOut:
    m_rows = db.scalars(
        select(SchedulingMetricRecord).where(SchedulingMetricRecord.experiment_id == rec.id)
    ).all()
    return SchedulingExperimentOut(
        id=rec.id,
        scenario=rec.scenario,
        policy=rec.policy,
        seed=rec.seed,
        repeat_seeds=rec.repeat_seeds,
        request_count=rec.request_count,
        concurrency=rec.concurrency,
        provenance=DataProvenance(rec.provenance),
        status=rec.status,
        created_at=_ensure_utc(rec.created_at),
        metrics=[
            SchedulingMetricOut(
                experiment_id=m.experiment_id,
                scenario=m.scenario,
                policy=m.policy,
                mean_latency_ms=m.mean_latency_ms,
                p95_latency_ms=m.p95_latency_ms,
                p99_latency_ms=m.p99_latency_ms,
                mean_queue_wait_ms=m.mean_queue_wait_ms,
                throughput_rps=m.throughput_rps,
                failure_rate=m.failure_rate,
                timeout_rate=m.timeout_rate,
                admission_rejection_rate=m.admission_rejection_rate,
                checkout_success_rate=m.checkout_success_rate,
                checkout_sla_violation_rate=m.checkout_sla_violation_rate,
                priority_satisfaction=m.priority_satisfaction,
                background_completion_rate=m.background_completion_rate,
                starvation_incidents=m.starvation_incidents,
                jains_fairness_index=m.jains_fairness_index,
                scheduling_overhead_ms=m.scheduling_overhead_ms,
                per_class=json.loads(m.per_class_json or "{}"),
                std_summary=json.loads(m.std_summary_json or "{}"),
            )
            for m in m_rows
        ],
    )


def get_scheduling_overview(db: Session) -> SchedulingOverviewOut:
    cfg = get_policy_config(db)
    q_snap = queue_manager.snapshot(cfg)

    reqs = db.scalars(
        select(SchedulingRequestRecord)
        .order_by(desc(SchedulingRequestRecord.arrived_at))
        .limit(100)
    ).all()
    decs = db.scalars(
        select(SchedulingDecisionRecord)
        .order_by(desc(SchedulingDecisionRecord.decided_at))
        .limit(20)
    ).all()
    exps = db.scalars(
        select(SchedulingExperimentRecord)
        .order_by(desc(SchedulingExperimentRecord.created_at))
        .limit(12)
    ).all()

    exp_outs = [_exp_to_out(db, e) for e in exps]
    latest_comp = exp_outs[0].metrics if exp_outs else []

    per_class_metrics: list[RequestClassMetricOut] = []
    for spec in ROUTE_SPECS.values():
        cls = spec["request_class"]
        cls_reqs = [r for r in reqs if r.request_class == cls]
        comp = [r for r in cls_reqs if r.status == "completed"]
        lats = [r.end_to_end_ms for r in comp]
        waits = [r.queue_wait_ms for r in comp]
        per_class_metrics.append(
            RequestClassMetricOut(
                request_class=cls,
                priority=int(spec["priority"]),
                submitted=len(cls_reqs),
                completed=len(comp),
                rejected=sum(1 for r in cls_reqs if r.status == "rejected"),
                deferred=sum(1 for r in cls_reqs if r.status == "deferred"),
                expired=sum(1 for r in cls_reqs if r.status == "expired"),
                throughput_rps=round(len(comp) / 10.0, 2) if comp else 0.0,
                mean_wait_ms=round(float(np.mean(waits)), 2) if waits else 0.0,
                mean_latency_ms=round(float(np.mean(lats)), 2) if lats else 0.0,
                p95_latency_ms=round(float(np.percentile(lats, 95)), 2) if lats else 0.0,
                failure_rate=round(
                    sum(1 for r in cls_reqs if r.status in ("failed", "rejected", "expired"))
                    / max(1, len(cls_reqs)),
                    4,
                )
                if cls_reqs
                else 0.0,
            )
        )

    all_comp = [r for r in reqs if r.status == "completed"]
    all_lats = [r.end_to_end_ms for r in all_comp]
    all_waits = [r.queue_wait_ms for r in all_comp]
    chk_comp = [r for r in all_comp if r.request_class == "checkout"]
    chk_sla_ok = sum(1 for r in chk_comp if r.sla_met)

    prov = DataProvenance.ACTUAL if any(r.provenance == "actual" for r in reqs) else (
        DataProvenance.SIMULATED if reqs else (
            DataProvenance.SYNTHETIC if exp_outs else DataProvenance.UNAVAILABLE
        )
    )

    sig_snap = _gather_phase5_to_8_signals(db)
    sig_ts = sig_snap.collected_at.isoformat() if sig_snap.collected_at else "unavailable"
    sig_age = f"{sig_snap.cache_age_sec:.3f}s" if sig_snap.cache_age_sec is not None else "n/a"
    return SchedulingOverviewOut(
        status="active",
        active_policy=cfg,
        queue=q_snap,
        provenance=prov,
        total_requests_processed=len(reqs),
        mean_queue_wait_ms=round(float(np.mean(all_waits)), 2) if all_waits else 0.0,
        p95_latency_ms=round(float(np.percentile(all_lats, 95)), 2) if all_lats else 0.0,
        admission_rejection_rate=round(
            sum(1 for r in reqs if r.status == "rejected") / max(1, len(reqs)), 4
        )
        if reqs
        else 0.0,
        checkout_sla_compliance_rate=round(chk_sla_ok / max(1, len(chk_comp)), 4)
        if chk_comp
        else 1.0,
        per_class_metrics=per_class_metrics,
        recent_requests=[_req_to_out(r) for r in reqs[:20]],
        recent_decisions=[
            SchedulingDecisionOut(
                id=d.id,
                request_id=d.request_id,
                request_class=d.request_class,
                policy=d.policy,
                decision=d.decision,
                score=d.score,
                queue_depth_at_decision=d.queue_depth_at_decision,
                reason=d.reason,
                decided_at=_ensure_utc(d.decided_at),
            )
            for d in decs
        ],
        experiments=exp_outs,
        latest_comparison=latest_comp,
        notes=[
            f"Queue backend: {q_snap.queue_backend} (Redis connected={q_snap.redis_connected}).",
            (
                f"Signal cache: collected_at={sig_ts}, cached={sig_snap.cached}, "
                f"age={sig_age}, intf={sig_snap.interference_penalty}, "
                f"forecast_ratio={sig_snap.forecast_pressure_ratio}."
            ),
            (
                "Client priority spoofing headers are ignored and logged; "
                "classification is server-side."
            ),
        ],
    )
