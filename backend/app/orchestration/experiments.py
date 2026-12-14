"""Seeded 4-strategy x 5-scenario experimental validation with identical workload traces."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np
from sqlalchemy.orm import Session

from app.models.orchestration import (
    OrchestrationBenchmarkMetricRecord,
    OrchestrationExperimentRecord,
)
from app.orchestration.loop import _exp_to_out
from app.scheduling.classifier import ROUTE_SPECS
from app.scheduling.experiments import _SCENARIO_WEIGHTS, compute_jains_fairness
from app.scheduling.policies import (
    QueuedEnvelope,
    SchedulerContextSignals,
    WfqState,
    select_next_request,
)
from app.schemas.orchestration import (
    OrchestrationExperimentOut,
    OrchestrationExperimentRunIn,
    StrategyLiteral,
)
from app.schemas.scheduling import SchedulingPolicyConfigOut

_ROUTE_BY_CLASS = {v["request_class"]: v for v in ROUTE_SPECS.values()}
_BASE_SERVICE_MS: dict[str, float] = {
    "checkout": 44.0,
    "cart": 22.0,
    "login": 20.0,
    "search": 26.0,
    "browse": 19.0,
    "background": 62.0,
}


@dataclass(frozen=True, slots=True)
class WorkloadTraceItem:
    """Immutable workload event shared identically across all 4 strategies for a given seed."""

    seq: int
    request_class: str
    priority: int
    arrived_ms: float
    deadline_ms: float
    target_sla_ms: int
    est_cpu: float
    base_service_ms: float


def generate_workload_trace(
    *,
    scenario: str,
    request_count: int,
    arrival_rps: float,
    seed: int,
) -> list[WorkloadTraceItem]:
    """Generate a deterministic arrival trace independent of scheduling/scaling strategy."""
    rng = np.random.default_rng(seed)
    dist = _SCENARIO_WEIGHTS.get(scenario, _SCENARIO_WEIGHTS["steady"])
    classes = list(dist.keys())
    probs = list(dist.values())
    mean_interarrival_ms = 1000.0 / max(1.0, arrival_rps)

    trace: list[WorkloadTraceItem] = []
    t_ms = 0.0
    for idx in range(request_count):
        gap = float(rng.exponential(mean_interarrival_ms))
        if scenario == "flash_sale" and 0.25 * request_count <= idx <= 0.65 * request_count:
            gap *= 0.35
        elif scenario == "high_priority_burst" and idx <= 0.50 * request_count:
            gap *= 0.45
        elif scenario == "gradual_drift":
            gap *= max(0.35, 1.0 - 0.65 * (idx / max(1, request_count)))
        t_ms += gap

        cls = str(rng.choice(classes, p=probs))
        spec = _ROUTE_BY_CLASS[cls]
        sla = int(spec["target_sla_ms"])
        base_ms = _BASE_SERVICE_MS[cls] * float(rng.uniform(0.85, 1.25))
        trace.append(
            WorkloadTraceItem(
                seq=idx + 1,
                request_class=cls,
                priority=int(spec["priority"]),
                arrived_ms=t_ms,
                deadline_ms=t_ms + sla,
                target_sla_ms=sla,
                est_cpu=float(spec["est_cpu"]),
                base_service_ms=base_ms,
            )
        )
    return trace


def compute_contention_interference(
    *,
    scenario: str,
    request_class: str,
    concurrent_busy_workers: int,
    concurrent_bg_workers: int,
    peer_worker_slots: int,
) -> float:
    """Uniform contention-driven interference multiplier (identical for all strategies).

    Depends solely on concurrent busy peer workers and co-located background demand,
    never on strategy identity.
    """
    denom = max(1, peer_worker_slots)
    contention_ratio = concurrent_busy_workers / denom
    bg_ratio = concurrent_bg_workers / denom
    mult = 1.0 + 0.15 * contention_ratio
    if scenario == "noisy_neighbour" and request_class != "background":
        mult += 0.05 + 0.40 * bg_ratio
    return mult


def simulate_strategy_on_trace(
    *,
    trace: list[WorkloadTraceItem],
    scenario: str,
    strategy: StrategyLiteral,
    initial_workers: int = 4,
    max_workers: int = 6,
    max_queue_capacity: int = 64,
) -> dict[str, float]:
    """Simulate one strategy over the exact shared WorkloadTraceItem sequence."""
    cfg = SchedulingPolicyConfigOut(
        max_queue_capacity=max_queue_capacity, overload_threshold_ratio=0.75
    )
    classes = list(_BASE_SERVICE_MS.keys())

    if strategy == "default_k8s":
        policy = "fifo"
        signals = SchedulerContextSignals()
    elif strategy == "fixed_priority":
        policy = "strict_priority"
        signals = SchedulerContextSignals()
    elif strategy == "optimization_no_agent":
        policy = "weighted_fair_queuing"
        signals = SchedulerContextSignals(interference_penalty=0.10)
    else:
        policy = "adaptive_priority"
        signals = SchedulerContextSignals(
            interference_penalty=0.15,
            forecast_pressure_ratio=1.35 if scenario in ("flash_sale", "gradual_drift") else 1.05,
            recommended_checkout_boost=12.0,
        )

    worker_free_at = [0.0] * initial_workers
    worker_busy_ms = [0.0] * initial_workers
    worker_active_class: list[str | None] = [None] * initial_workers
    scaling_actions = 0
    oscillation_events = 0
    rollbacks = 0
    exec_overhead_ms = 0.0
    last_scale_ms = -10000.0
    last_scale_direction: str | None = None
    post_scale_breaches = 0

    # Static optimization_no_agent performs one-shot pre-run scale-up (+1 worker) with rollout cost
    if strategy == "optimization_no_agent" and len(worker_free_at) < max_workers:
        worker_free_at.append(150.0)
        worker_busy_ms.append(0.0)
        worker_active_class.append(None)
        scaling_actions += 1
        exec_overhead_ms += 150.0
        last_scale_direction = "up"

    queue: list[QueuedEnvelope] = []
    wfq = WfqState()
    arr_idx = 0

    submitted = {c: 0 for c in classes}
    completed = {c: 0 for c in classes}
    dropped = {c: 0 for c in classes}
    expired = {c: 0 for c in classes}
    failed = {c: 0 for c in classes}
    latencies: list[float] = []
    checkout_lats: list[float] = []
    checkout_sla_breach = 0
    starvation_incidents = 0
    slowdown_ratios: list[float] = []

    while arr_idx < len(trace) or queue:
        next_worker_idx = int(np.argmin(worker_free_at))
        next_free = worker_free_at[next_worker_idx]

        if not queue and arr_idx < len(trace) and trace[arr_idx].arrived_ms > next_free:
            next_free = trace[arr_idx].arrived_ms
            worker_free_at[next_worker_idx] = next_free

        while arr_idx < len(trace) and trace[arr_idx].arrived_ms <= next_free:
            item = trace[arr_idx]
            arr_idx += 1
            submitted[item.request_class] += 1
            fill = len(queue) / max(1, cfg.max_queue_capacity)
            overload = fill >= cfg.overload_threshold_ratio

            if len(queue) >= cfg.max_queue_capacity:
                dropped[item.request_class] += 1
                continue
            if overload and policy != "fifo":
                if item.request_class == "background" and cfg.background_defer_on_overload:
                    dropped[item.request_class] += 1
                    continue
                if item.request_class in ("browse", "search") and fill >= 0.90:
                    dropped[item.request_class] += 1
                    continue

            queue.append(
                QueuedEnvelope(
                    request_id=f"sim-{item.seq}",
                    seq=item.seq,
                    request_class=item.request_class,
                    priority=item.priority,
                    arrived_ms=item.arrived_ms,
                    deadline_ms=item.deadline_ms,
                    target_sla_ms=item.target_sla_ms,
                    est_cpu=item.est_cpu,
                )
            )

        # Adaptive scaling: scale up >=55%, scale down <=15%, rollback on SLA breach
        fill_now = len(queue) / max(1, cfg.max_queue_capacity)
        if strategy == "full_adaptive_orchestration":
            if (
                len(worker_free_at) < max_workers
                and fill_now >= 0.55
                and (next_free - last_scale_ms) >= 500.0
            ):
                worker_free_at.append(next_free + 150.0)
                worker_busy_ms.append(0.0)
                worker_active_class.append(None)
                scaling_actions += 1
                exec_overhead_ms += 150.0
                if last_scale_direction == "down":
                    oscillation_events += 1
                last_scale_direction = "up"
                last_scale_ms = next_free
                post_scale_breaches = 0
            elif (
                len(worker_free_at) > initial_workers
                and post_scale_breaches >= 3
                and (next_free - last_scale_ms) >= 300.0
                and worker_free_at[-1] <= next_free
            ):
                worker_free_at.pop()
                worker_busy_ms.pop()
                worker_active_class.pop()
                rollbacks += 1
                scaling_actions += 1
                exec_overhead_ms += 120.0
                last_scale_direction = "down"
                last_scale_ms = next_free
                post_scale_breaches = 0
            elif (
                len(worker_free_at) > initial_workers
                and fill_now <= 0.15
                and (next_free - last_scale_ms) >= 700.0
                and worker_free_at[-1] <= next_free
            ):
                worker_free_at.pop()
                worker_busy_ms.pop()
                worker_active_class.pop()
                scaling_actions += 1
                exec_overhead_ms += 80.0
                if last_scale_direction == "up":
                    oscillation_events += 1
                last_scale_direction = "down"
                last_scale_ms = next_free

        # Prune expired items and account for them explicitly
        still_valid: list[QueuedEnvelope] = []
        for q in queue:
            if next_free > q.deadline_ms:
                expired[q.request_class] += 1
            else:
                still_valid.append(q)
        queue = still_valid
        if not queue:
            continue

        chosen, _, _ = select_next_request(
            queue,
            policy=policy,  # type: ignore[arg-type]
            config=cfg,
            now_ms=next_free,
            queue_fill_ratio=len(queue) / max(1, cfg.max_queue_capacity),
            wfq_state=wfq,
            signals=signals,
        )
        if chosen is None:
            continue

        queue = [q for q in queue if q.request_id != chosen.request_id]
        src_item = trace[chosen.seq - 1]

        # Contention-driven interference model: identical formula for all strategies
        concurrent_busy = sum(
            1 for i, t in enumerate(worker_free_at) if i != next_worker_idx and t > next_free
        )
        concurrent_bg = sum(
            1
            for i, t in enumerate(worker_free_at)
            if i != next_worker_idx and t > next_free and worker_active_class[i] == "background"
        )
        intf_mult = compute_contention_interference(
            scenario=scenario,
            request_class=chosen.request_class,
            concurrent_busy_workers=concurrent_busy,
            concurrent_bg_workers=concurrent_bg,
            peer_worker_slots=len(worker_free_at) - 1,
        )

        exec_ms = src_item.base_service_ms * intf_mult
        slowdown_ratios.append(intf_mult - 1.0)

        wait_ms = max(0.0, next_free - chosen.arrived_ms)
        e2e_ms = wait_ms + exec_ms
        worker_free_at[next_worker_idx] = next_free + exec_ms
        worker_busy_ms[next_worker_idx] += exec_ms
        worker_active_class[next_worker_idx] = chosen.request_class

        completed[chosen.request_class] += 1
        latencies.append(e2e_ms)
        if wait_ms > cfg.starvation_threshold_ms:
            starvation_incidents += 1
        if chosen.request_class == "checkout":
            checkout_lats.append(e2e_ms)
            if e2e_ms > chosen.target_sla_ms:
                checkout_sla_breach += 1
                if len(worker_free_at) > initial_workers:
                    post_scale_breaches += 1

    for cls in classes:
        if submitted[cls] > 0 and completed[cls] == 0:
            starvation_incidents += 1

    comp_ratios = [completed[c] / max(1, submitted[c]) for c in classes if submitted[c] > 0]
    jains = compute_jains_fairness(comp_ratios)

    lat_arr = np.asarray(latencies, dtype=float) if latencies else np.array([0.0])
    sim_span_ms = max(1.0, max(worker_free_at))
    total_avail_ms = sim_span_ms * len(worker_free_at)
    res_eff = min(1.0, sum(worker_busy_ms) / max(1.0, total_avail_ms))

    total_submitted = sum(submitted.values())
    total_completed = sum(completed.values())
    total_dropped = sum(dropped.values())
    total_expired = sum(expired.values())
    total_failed = sum(failed.values())
    chk_sub = max(1, submitted["checkout"])
    chk_comp = completed["checkout"]
    chk_non_compliant = (
        checkout_sla_breach + expired["checkout"] + dropped["checkout"] + failed["checkout"]
    )
    return {
        "checkout_success": chk_comp / chk_sub,
        "p95_ms": float(np.percentile(lat_arr, 95)),
        "p99_ms": float(np.percentile(lat_arr, 99)),
        "sla_viol": chk_non_compliant / chk_sub,
        "throughput": total_completed / (sim_span_ms / 1000.0),
        "fairness": jains,
        "starvation": float(starvation_incidents),
        "res_eff": res_eff,
        "intf": float(np.mean(slowdown_ratios)) if slowdown_ratios else 0.0,
        "scaling": float(scaling_actions),
        "oscillations": float(oscillation_events),
        "exec_oh": exec_overhead_ms,
        # Action churn proxy: 1 / (1 + rollbacks + 0.05 * scaling_actions + 0.25 * oscillations)
        "stability": 1.0
        / (
            1.0
            + float(rollbacks)
            + 0.05 * float(scaling_actions)
            + 0.25 * float(oscillation_events)
        ),
        "rollbacks": float(rollbacks),
        "submitted": float(total_submitted),
        "completed": float(total_completed),
        "dropped": float(total_dropped),
        "expired": float(total_expired),
        "failed": float(total_failed),
        "completion_rate": total_completed / max(1, total_submitted),
    }


def run_orchestration_experiment(
    db: Session, payload: OrchestrationExperimentRunIn
) -> OrchestrationExperimentOut:
    """Run all strategies over identical per-seed traces; report mean & sample std (ddof=1)."""
    exp_id = f"oexp-{uuid.uuid4().hex[:8]}"
    exp = OrchestrationExperimentRecord(
        id=exp_id,
        scenario=payload.scenario,
        seed=payload.seed,
        repeat_seeds=payload.repeat_seeds,
        request_count=payload.request_count,
        concurrency=payload.concurrency,
        provenance="synthetic",
        status="completed",
    )
    db.add(exp)

    # Separate arrival rate from initial worker pool capacity (initial_workers=4)
    arrival_rps = payload.concurrency * 3.5
    traces = [
        generate_workload_trace(
            scenario=payload.scenario,
            request_count=payload.request_count,
            arrival_rps=arrival_rps,
            seed=payload.seed + i,
        )
        for i in range(payload.repeat_seeds)
    ]

    ddof = 1 if payload.repeat_seeds > 1 else 0
    for strat in payload.strategies:
        runs = [
            simulate_strategy_on_trace(
                trace=tr,
                scenario=payload.scenario,
                strategy=strat,
                initial_workers=4,
                max_workers=6,
            )
            for tr in traces
        ]
        db.add(
            OrchestrationBenchmarkMetricRecord(
                experiment_id=exp_id,
                scenario=payload.scenario,
                strategy=strat,
                sample_count=len(runs),
                checkout_success_mean=round(
                    float(np.mean([r["checkout_success"] for r in runs])), 4
                ),
                checkout_success_std=round(
                    float(np.std([r["checkout_success"] for r in runs], ddof=ddof)), 4
                ),
                p95_latency_mean_ms=round(float(np.mean([r["p95_ms"] for r in runs])), 2),
                p95_latency_std_ms=round(
                    float(np.std([r["p95_ms"] for r in runs], ddof=ddof)), 2
                ),
                p99_latency_mean_ms=round(float(np.mean([r["p99_ms"] for r in runs])), 2),
                sla_violation_rate_mean=round(float(np.mean([r["sla_viol"] for r in runs])), 4),
                throughput_rps_mean=round(float(np.mean([r["throughput"] for r in runs])), 2),
                jains_fairness_mean=round(float(np.mean([r["fairness"] for r in runs])), 4),
                starvation_incidents_mean=round(float(np.mean([r["starvation"] for r in runs])), 2),
                resource_efficiency_score=round(float(np.mean([r["res_eff"] for r in runs])), 3),
                interference_score=round(float(np.mean([r["intf"] for r in runs])), 4),
                scaling_actions_count=round(float(np.mean([r["scaling"] for r in runs])), 2),
                execution_overhead_ms=round(float(np.mean([r["exec_oh"] for r in runs])), 2),
                stability_score=round(float(np.mean([r["stability"] for r in runs])), 3),
                rollback_count=round(float(np.mean([r["rollbacks"] for r in runs])), 2),
                submitted_count_mean=round(float(np.mean([r["submitted"] for r in runs])), 2),
                completed_count_mean=round(float(np.mean([r["completed"] for r in runs])), 2),
                dropped_count_mean=round(float(np.mean([r["dropped"] for r in runs])), 2),
                expired_count_mean=round(float(np.mean([r["expired"] for r in runs])), 2),
                failed_count_mean=round(float(np.mean([r["failed"] for r in runs])), 2),
                completion_rate_mean=round(float(np.mean([r["completion_rate"] for r in runs])), 4),
                oscillation_events_count=round(
                    float(np.mean([r["oscillations"] for r in runs])), 2
                ),
            )
        )

    db.commit()
    return _exp_to_out(db, exp)
