"""Five deterministic request scheduling policies: FIFO, Strict, WFQ, EDF, Adaptive."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.schemas.scheduling import SchedulingPolicyConfigOut, SchedulingPolicyLiteral


@dataclass(slots=True)
class QueuedEnvelope:
    """In-queue request metadata used by policy selection."""

    request_id: str
    seq: int
    request_class: str
    priority: int
    arrived_ms: float
    deadline_ms: float
    target_sla_ms: int
    est_cpu: float
    retry_count: int = 0
    cancelled: bool = False


@dataclass(slots=True)
class SchedulerContextSignals:
    """Optional Phase 5-8 signals informing Adaptive Priority without overriding guardrails."""

    interference_penalty: float | None = None
    forecast_pressure_ratio: float | None = None
    unhealthy_services: set[str] = field(default_factory=set)
    recommended_checkout_boost: float = 0.0
    collected_at: datetime | None = None
    cached: bool = False
    cache_age_sec: float | None = None


class WfqState:
    """Virtual finish-time tracker for Weighted Fair Queuing."""

    def __init__(self) -> None:
        self.virtual_clock: float = 0.0
        self.class_finish: dict[str, float] = {}

    def peek_score(self, env: QueuedEnvelope, weights: dict[str, int]) -> float:
        w = max(1, int(weights.get(env.request_class, 1)))
        prev = self.class_finish.get(env.request_class, self.virtual_clock)
        start = max(self.virtual_clock, prev)
        return start + (1.0 / w)

    def commit_dispatch(self, env: QueuedEnvelope, weights: dict[str, int]) -> None:
        w = max(1, int(weights.get(env.request_class, 1)))
        prev = self.class_finish.get(env.request_class, self.virtual_clock)
        start = max(self.virtual_clock, prev)
        finish = start + (1.0 / w)
        self.class_finish[env.request_class] = finish
        self.virtual_clock = min(self.class_finish.values()) if self.class_finish else finish


def select_next_request(
    candidates: list[QueuedEnvelope],
    *,
    policy: SchedulingPolicyLiteral,
    config: SchedulingPolicyConfigOut,
    now_ms: float,
    queue_fill_ratio: float,
    wfq_state: WfqState,
    signals: SchedulerContextSignals | None = None,
) -> tuple[QueuedEnvelope | None, float, str]:
    """Select the next eligible non-expired request according to the active policy."""
    eligible = [
        c for c in candidates if not c.cancelled and now_ms <= c.deadline_ms
    ]
    if not eligible:
        return None, 0.0, "No eligible non-expired requests in queue."

    sig = signals or SchedulerContextSignals()

    if policy == "fifo":
        chosen = min(eligible, key=lambda c: (c.arrived_ms, c.seq))
        return chosen, float(chosen.seq), f"FIFO earliest arrival (seq={chosen.seq})."

    if policy == "strict_priority":
        chosen = min(eligible, key=lambda c: (-c.priority, c.arrived_ms, c.seq))
        return (
            chosen,
            float(chosen.priority),
            f"Strict priority selected {chosen.request_class} (prio={chosen.priority}).",
        )

    if policy == "weighted_fair_queuing":
        chosen = min(
            eligible,
            key=lambda c: (wfq_state.peek_score(c, config.wfq_weights), c.arrived_ms, c.seq),
        )
        score = wfq_state.peek_score(chosen, config.wfq_weights)
        wfq_state.commit_dispatch(chosen, config.wfq_weights)
        w_cls = config.wfq_weights.get(chosen.request_class, 1)
        return (
            chosen,
            round(score, 4),
            f"WFQ virtual finish time {score:.3f} (weight={w_cls}).",
        )

    if policy == "earliest_deadline_first":
        chosen = min(eligible, key=lambda c: (c.deadline_ms, -c.priority, c.seq))
        slack = max(0.0, chosen.deadline_ms - now_ms)
        return (
            chosen,
            round(slack, 2),
            f"EDF earliest deadline slack={slack:.1f}ms for {chosen.request_class}.",
        )

    # adaptive_priority: criticality + deadline urgency + aging anti-starvation + Phase 5-7 context
    def _adaptive_score(c: QueuedEnvelope) -> float:
        wait_ms = max(0.0, now_ms - c.arrived_ms)
        slack_ms = max(10.0, c.deadline_ms - now_ms)
        urgency = 4000.0 / slack_ms
        aging_boost = (wait_ms / 1000.0) * config.aging_boost_per_sec
        pressure_boost = (
            18.0 * queue_fill_ratio if c.request_class == "checkout" else 0.0
        )
        pressure_ratio = (
            sig.forecast_pressure_ratio if sig.forecast_pressure_ratio is not None else 1.0
        )
        forecast_boost = (
            10.0 * max(0.0, pressure_ratio - 1.0)
            if c.request_class in ("checkout", "cart")
            else 0.0
        )
        intf_val = sig.interference_penalty if sig.interference_penalty is not None else 0.0
        intf_penalty = (
            -8.0 * intf_val if c.request_class == "background" else 0.0
        )
        return (
            float(c.priority)
            + urgency
            + aging_boost
            + pressure_boost
            + forecast_boost
            + sig.recommended_checkout_boost * (1.0 if c.request_class == "checkout" else 0.0)
            + intf_penalty
        )

    chosen = max(eligible, key=_adaptive_score)
    score = round(_adaptive_score(chosen), 3)
    return (
        chosen,
        score,
        (
            f"Adaptive score={score:.2f} (prio={chosen.priority}, "
            f"wait={max(0.0, now_ms - chosen.arrived_ms):.0f}ms, "
            f"fill={queue_fill_ratio * 100:.0f}%)."
        ),
    )
