"""Seeded discrete-event policy benchmark runner with Jain's fairness and SLA analysis."""

from __future__ import annotations

import time
import uuid

import numpy as np

from app.scheduling.classifier import ROUTE_SPECS
from app.scheduling.policies import (
    QueuedEnvelope,
    SchedulerContextSignals,
    WfqState,
    select_next_request,
)
from app.schemas.scheduling import (
    SchedulingMetricOut,
    SchedulingPolicyConfigOut,
    SchedulingPolicyLiteral,
)

_SCENARIO_WEIGHTS: dict[str, dict[str, float]] = {
    "steady": {
        "checkout": 0.15,
        "cart": 0.15,
        "login": 0.15,
        "search": 0.20,
        "browse": 0.25,
        "background": 0.10,
    },
    "flash_sale": {
        "checkout": 0.30,
        "cart": 0.22,
        "login": 0.12,
        "search": 0.14,
        "browse": 0.14,
        "background": 0.08,
    },
    "noisy_neighbour": {
        "checkout": 0.18,
        "cart": 0.14,
        "login": 0.10,
        "search": 0.14,
        "browse": 0.16,
        "background": 0.28,
    },
    "high_priority_burst": {
        "checkout": 0.36,
        "cart": 0.24,
        "login": 0.16,
        "search": 0.08,
        "browse": 0.08,
        "background": 0.08,
    },
    "gradual_drift": {
        "checkout": 0.22,
        "cart": 0.18,
        "login": 0.14,
        "search": 0.16,
        "browse": 0.18,
        "background": 0.12,
    },
}

_ROUTE_BY_CLASS = {v["request_class"]: v for v in ROUTE_SPECS.values()}


def compute_jains_fairness(completion_ratios: list[float]) -> float:
    """Compute Jain's Fairness Index J(x) = (sum x_i)^2 / (n * sum x_i^2)."""
    n = len(completion_ratios)
    if n == 0:
        return 1.0
    s = sum(completion_ratios)
    sq = sum(x * x for x in completion_ratios)
    if sq <= 1e-12:
        return 1.0
    return round((s * s) / (n * sq), 4)


def run_seeded_policy_simulation(
    *,
    experiment_id: str,
    scenario: str,
    policy: SchedulingPolicyLiteral,
    config: SchedulingPolicyConfigOut,
    request_count: int,
    concurrency: int,
    seed: int,
    signals: SchedulerContextSignals | None = None,
) -> SchedulingMetricOut:
    """Run deterministic discrete-event simulation comparing one policy under identical workload."""
    rng = np.random.default_rng(seed)
    dist = _SCENARIO_WEIGHTS.get(scenario, _SCENARIO_WEIGHTS["steady"])
    classes = list(dist.keys())
    probs = np.array([dist[c] for c in classes], dtype=float)
    probs /= probs.sum()

    # Inter-arrival rate creates controlled contention vs concurrency workers
    mean_interarrival_ms = max(4.0, 26.0 / max(1, concurrency / 4.0))
    if scenario in ("flash_sale", "high_priority_burst"):
        mean_interarrival_ms *= 0.65

    arrivals: list[QueuedEnvelope] = []
    t_cursor = 0.0
    for idx in range(request_count):
        cls = str(rng.choice(classes, p=probs))
        spec = _ROUTE_BY_CLASS[cls]
        t_cursor += float(rng.exponential(mean_interarrival_ms))
        sla = int(spec["target_sla_ms"])
        arrivals.append(
            QueuedEnvelope(
                request_id=f"sim-{uuid.uuid4().hex[:6]}",
                seq=idx + 1,
                request_class=cls,
                priority=int(spec["priority"]),
                arrived_ms=t_cursor,
                deadline_ms=t_cursor + sla,
                target_sla_ms=sla,
                est_cpu=float(spec["est_cpu"]),
            )
        )

    worker_free_at = [0.0] * max(1, min(concurrency, 6))
    queue: list[QueuedEnvelope] = []
    wfq = WfqState()
    arr_idx = 0
    sched_overhead_ms = 0.0

    # Counters
    submitted = {c: 0 for c in classes}
    completed = {c: 0 for c in classes}
    rejected = {c: 0 for c in classes}
    expired = {c: 0 for c in classes}
    deferred = {c: 0 for c in classes}
    latencies: list[float] = []
    waits: list[float] = []
    checkout_lats: list[float] = []
    checkout_sla_breach = 0
    starvation_incidents = 0
    priority_satisfied_pairs = 0
    total_priority_pairs = 0

    def _service_duration_ms(cls: str) -> float:
        base = {
            "checkout": 44.0,
            "cart": 22.0,
            "login": 20.0,
            "search": 26.0,
            "browse": 19.0,
            "background": 62.0,
        }[cls]
        noise = float(rng.uniform(0.85, 1.25))
        intf_mult = 1.35 if (scenario == "noisy_neighbour" and cls == "checkout") else 1.0
        return base * noise * intf_mult

    # Event-driven loop over worker completions & arrivals
    while arr_idx < len(arrivals) or queue:
        next_worker_idx = int(np.argmin(worker_free_at))
        next_free = worker_free_at[next_worker_idx]

        # Admit any arrivals that occur at or before next_free (or jump to next arrival if idle)
        if not queue and arr_idx < len(arrivals) and arrivals[arr_idx].arrived_ms > next_free:
            next_free = arrivals[arr_idx].arrived_ms
            worker_free_at[next_worker_idx] = next_free

        while arr_idx < len(arrivals) and arrivals[arr_idx].arrived_ms <= next_free:
            req = arrivals[arr_idx]
            arr_idx += 1
            submitted[req.request_class] += 1
            fill = len(queue) / max(1, config.max_queue_capacity)
            overload = fill >= config.overload_threshold_ratio

            if len(queue) >= config.max_queue_capacity:
                rejected[req.request_class] += 1
                continue
            if overload and policy != "fifo":
                if req.request_class == "background" and config.background_defer_on_overload:
                    deferred[req.request_class] += 1
                    continue
                if req.request_class in ("browse", "search") and fill >= 0.90:
                    rejected[req.request_class] += 1
                    continue
            queue.append(req)

        # Prune expired
        still_valid: list[QueuedEnvelope] = []
        for q in queue:
            if next_free > q.deadline_ms:
                expired[q.request_class] += 1
            else:
                still_valid.append(q)
        queue = still_valid

        if not queue:
            continue

        t0 = time.perf_counter()
        chosen, _, _ = select_next_request(
            queue,
            policy=policy,
            config=config,
            now_ms=next_free,
            queue_fill_ratio=len(queue) / max(1, config.max_queue_capacity),
            wfq_state=wfq,
            signals=signals,
        )
        sched_overhead_ms += (time.perf_counter() - t0) * 1000.0
        if chosen is None:
            continue

        # Track priority inversion against remaining queued items
        for other in queue:
            if other.request_id != chosen.request_id and other.priority != chosen.priority:
                total_priority_pairs += 1
                if chosen.priority > other.priority:
                    priority_satisfied_pairs += 1

        queue = [q for q in queue if q.request_id != chosen.request_id]
        wait_ms = max(0.0, next_free - chosen.arrived_ms)
        exec_ms = _service_duration_ms(chosen.request_class)
        e2e_ms = wait_ms + exec_ms
        worker_free_at[next_worker_idx] = next_free + exec_ms

        completed[chosen.request_class] += 1
        waits.append(wait_ms)
        latencies.append(e2e_ms)
        if wait_ms > config.starvation_threshold_ms:
            starvation_incidents += 1
        if chosen.request_class == "checkout":
            checkout_lats.append(e2e_ms)
            if e2e_ms > chosen.target_sla_ms:
                checkout_sla_breach += 1

    # Account for complete class starvation (0 completed when submitted > 0)
    for cls in classes:
        if submitted[cls] > 0 and completed[cls] == 0:
            starvation_incidents += 1

    total_sub = max(1, sum(submitted.values()))
    total_comp = sum(completed.values())
    total_rej = sum(rejected.values())
    total_exp = sum(expired.values())
    sim_span_sec = max(0.1, max(worker_free_at) / 1000.0)

    comp_ratios = [completed[c] / max(1, submitted[c]) for c in classes if submitted[c] > 0]
    jains = compute_jains_fairness(comp_ratios)

    lat_arr = np.asarray(latencies, dtype=float) if latencies else np.array([0.0])
    wait_arr = np.asarray(waits, dtype=float) if waits else np.array([0.0])

    chk_sub = max(1, submitted["checkout"])
    chk_comp = completed["checkout"]
    bg_sub = max(1, submitted["background"])
    bg_comp = completed["background"]

    per_class = {
        c: {
            "submitted": float(submitted[c]),
            "completed": float(completed[c]),
            "rejected": float(rejected[c]),
            "deferred": float(deferred[c]),
            "expired": float(expired[c]),
            "completion_rate": round(completed[c] / max(1, submitted[c]), 4),
        }
        for c in classes
    }

    return SchedulingMetricOut(
        experiment_id=experiment_id,
        scenario=scenario,
        policy=policy,
        mean_latency_ms=round(float(np.mean(lat_arr)), 2),
        p95_latency_ms=round(float(np.percentile(lat_arr, 95)), 2),
        p99_latency_ms=round(float(np.percentile(lat_arr, 99)), 2),
        mean_queue_wait_ms=round(float(np.mean(wait_arr)), 2),
        throughput_rps=round(total_comp / sim_span_sec, 2),
        failure_rate=round((total_rej + total_exp) / total_sub, 4),
        timeout_rate=round(total_exp / total_sub, 4),
        admission_rejection_rate=round(total_rej / total_sub, 4),
        checkout_success_rate=round(chk_comp / chk_sub, 4),
        checkout_sla_violation_rate=round(checkout_sla_breach / max(1, len(checkout_lats)), 4),
        priority_satisfaction=(
            round(priority_satisfied_pairs / total_priority_pairs, 4)
            if total_priority_pairs > 0
            else 1.0
        ),
        background_completion_rate=round(bg_comp / bg_sub, 4),
        starvation_incidents=starvation_incidents,
        jains_fairness_index=jains,
        scheduling_overhead_ms=round(sched_overhead_ms, 3),
        per_class=per_class,
        std_summary={},
    )


def aggregate_repeated_metrics(runs: list[SchedulingMetricOut]) -> SchedulingMetricOut:
    """Aggregate repeated seeded runs into mean + std summary."""
    if len(runs) == 1:
        return runs[0]
    first = runs[0]
    return SchedulingMetricOut(
        experiment_id=first.experiment_id,
        scenario=first.scenario,
        policy=first.policy,
        mean_latency_ms=round(float(np.mean([r.mean_latency_ms for r in runs])), 2),
        p95_latency_ms=round(float(np.mean([r.p95_latency_ms for r in runs])), 2),
        p99_latency_ms=round(float(np.mean([r.p99_latency_ms for r in runs])), 2),
        mean_queue_wait_ms=round(float(np.mean([r.mean_queue_wait_ms for r in runs])), 2),
        throughput_rps=round(float(np.mean([r.throughput_rps for r in runs])), 2),
        failure_rate=round(float(np.mean([r.failure_rate for r in runs])), 4),
        timeout_rate=round(float(np.mean([r.timeout_rate for r in runs])), 4),
        admission_rejection_rate=round(
            float(np.mean([r.admission_rejection_rate for r in runs])), 4
        ),
        checkout_success_rate=round(float(np.mean([r.checkout_success_rate for r in runs])), 4),
        checkout_sla_violation_rate=round(
            float(np.mean([r.checkout_sla_violation_rate for r in runs])), 4
        ),
        priority_satisfaction=round(float(np.mean([r.priority_satisfaction for r in runs])), 4),
        background_completion_rate=round(
            float(np.mean([r.background_completion_rate for r in runs])), 4
        ),
        starvation_incidents=int(round(float(np.mean([r.starvation_incidents for r in runs])))),
        jains_fairness_index=round(float(np.mean([r.jains_fairness_index for r in runs])), 4),
        scheduling_overhead_ms=round(float(np.mean([r.scheduling_overhead_ms for r in runs])), 3),
        per_class=first.per_class,
        std_summary={
            "mean_latency_ms_std": round(float(np.std([r.mean_latency_ms for r in runs])), 2),
            "p95_latency_ms_std": round(float(np.std([r.p95_latency_ms for r in runs])), 2),
            "jains_fairness_std": round(float(np.std([r.jains_fairness_index for r in runs])), 4),
        },
    )
