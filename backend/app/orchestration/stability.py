"""Oscillation, cooldown, hysteresis, and crash-recovery guards for Phase 11."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.orchestration import OrchestrationCycleRecord
from app.schemas.orchestration import OrchestrationPolicyConfigOut


@dataclass(slots=True)
class StabilityCheckResult:
    allowed: bool
    reason: str
    skip_status: str | None = None  # skipped_cooldown | skipped_hysteresis


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def recover_interrupted_cycles(db: Session) -> int:
    """Safely mark any left-over 'running' cycles from an interrupted process as 'interrupted'."""
    stale = db.scalars(
        select(OrchestrationCycleRecord).where(OrchestrationCycleRecord.status == "running")
    ).all()
    if not stale:
        return 0
    now = datetime.now(UTC)
    for row in stale:
        row.status = "interrupted"
        row.completed_at = now
        row.summary = f"{row.summary} [Recovered as interrupted after restart]".strip()
    db.commit()
    return len(stale)


def check_stability_guards(
    db: Session,
    *,
    policy: OrchestrationPolicyConfigOut,
    scenario: str,
    observed_latency_ms: float | None,
    bypass_cooldown: bool = False,
) -> StabilityCheckResult:
    """Enforce concurrency cap, cooldown, hourly action budget, and steady-state hysteresis."""
    running = db.scalars(
        select(OrchestrationCycleRecord).where(OrchestrationCycleRecord.status == "running")
    ).all()
    if len(running) >= policy.max_concurrent_cycles:
        return StabilityCheckResult(
            allowed=False,
            reason=f"Max concurrent cycles ({policy.max_concurrent_cycles}) active.",
            skip_status="skipped_cooldown",
        )

    now = datetime.now(UTC)
    if not bypass_cooldown and policy.cooldown_sec > 0:
        last = db.scalars(
            select(OrchestrationCycleRecord)
            .where(
                OrchestrationCycleRecord.status.in_(
                    ["completed", "awaiting_approval", "executing"]
                )
            )
            .order_by(desc(OrchestrationCycleRecord.started_at))
        ).first()
        if last is not None:
            elapsed = (now - _ensure_utc(last.started_at)).total_seconds()
            if elapsed < policy.cooldown_sec:
                return StabilityCheckResult(
                    allowed=False,
                    reason=(
                        f"Cooldown active ({elapsed:.1f}s < {policy.cooldown_sec}s); "
                        "preventing oscillation."
                    ),
                    skip_status="skipped_cooldown",
                )

    hour_ago = now - timedelta(hours=1)
    recent_actions = db.scalars(
        select(OrchestrationCycleRecord).where(
            OrchestrationCycleRecord.started_at >= hour_ago,
            OrchestrationCycleRecord.execution_plan_id.is_not(None),
        )
    ).all()
    if not bypass_cooldown and len(recent_actions) >= policy.max_actions_per_hour:
        return StabilityCheckResult(
            allowed=False,
            reason=f"Hourly action budget ({policy.max_actions_per_hour}/hr) exhausted.",
            skip_status="skipped_cooldown",
        )

    if (
        scenario == "steady"
        and observed_latency_ms is not None
        and observed_latency_ms < (600.0 - policy.hysteresis_latency_delta_ms)
        and not bypass_cooldown
    ):
        return StabilityCheckResult(
            allowed=False,
            reason=(
                f"Steady-state hysteresis: observed latency {observed_latency_ms:.1f}ms is "
                f"below trigger band ({600.0 - policy.hysteresis_latency_delta_ms:.1f}ms)."
            ),
            skip_status="skipped_hysteresis",
        )

    return StabilityCheckResult(allowed=True, reason="Stability guards passed.")
