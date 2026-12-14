"""Oscillation, cooldown, hysteresis, and crash-recovery guards for Phase 11."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.orchestration import OrchestrationCycleRecord
from app.schemas.orchestration import OrchestrationPolicyConfigOut

STALE_CYCLE_LEASE_SEC = 120


@dataclass(slots=True)
class StabilityCheckResult:
    allowed: bool
    reason: str
    skip_status: str | None = None  # skipped_cooldown | skipped_hysteresis


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def touch_cycle_heartbeat(
    db: Session,
    cycle: OrchestrationCycleRecord,
    *,
    lease_sec: int = STALE_CYCLE_LEASE_SEC,
) -> None:
    """Refresh persisted heartbeat and lease expiration for an active cycle."""
    now = datetime.now(UTC)
    cycle.last_heartbeat_at = now
    cycle.lease_expires_at = now + timedelta(seconds=lease_sec)
    db.commit()


def recover_interrupted_cycles(db: Session, *, exclude_cycle_id: str | None = None) -> int:
    """Mark ONLY stale 'running' cycles (expired lease) as 'interrupted' without replaying."""
    stmt = select(OrchestrationCycleRecord).where(OrchestrationCycleRecord.status == "running")
    if exclude_cycle_id:
        stmt = stmt.where(OrchestrationCycleRecord.id != exclude_cycle_id)
    running_rows = db.scalars(stmt).all()
    if not running_rows:
        return 0
    now = datetime.now(UTC)
    stale: list[OrchestrationCycleRecord] = []
    for row in running_rows:
        lease_exp = _ensure_utc(row.lease_expires_at) if row.lease_expires_at else None
        if lease_exp is not None and lease_exp > now:
            continue
        stale.append(row)
    if not stale:
        return 0
    for row in stale:
        stages = json.loads(row.stages_json or "[]")
        stages.append(
            {
                "stage_order": len(stages) + 1,
                "stage_name": "recovery_decision",
                "status": "interrupted",
                "evidence_ref": row.execution_plan_id or row.recommendation_id,
                "detail": (
                    "Recovered after lease expiration; completed stages and execution_plan_id "
                    "preserved; no execution actions auto-replayed."
                ),
                "timestamp": now.isoformat(),
            }
        )
        row.stages_json = json.dumps(stages)
        row.status = "interrupted"
        row.completed_at = now
        row.summary = f"{row.summary} [Recovered as interrupted; manual review required]".strip()
    db.commit()
    return len(stale)


def check_stability_guards(
    db: Session,
    *,
    policy: OrchestrationPolicyConfigOut,
    scenario: str,
    observed_latency_ms: float | None,
    bypass_cooldown: bool = False,
    exclude_cycle_id: str | None = None,
) -> StabilityCheckResult:
    """Enforce concurrency cap, cooldown, hourly action budget, and steady-state hysteresis."""
    stmt = select(OrchestrationCycleRecord).where(OrchestrationCycleRecord.status == "running")
    if exclude_cycle_id:
        stmt = stmt.where(OrchestrationCycleRecord.id != exclude_cycle_id)
    running = db.scalars(stmt).all()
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
                    [
                        "completed",
                        "completed_observe_only",
                        "completed_recommendation_only",
                        "awaiting_approval",
                        "executing",
                    ]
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
