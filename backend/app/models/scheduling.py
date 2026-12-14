"""SQLAlchemy ORM models for Phase 9 Request-Level Scheduling Engine."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class SchedulingRequestRecord(Base):
    """Individual scheduled request lifecycle, queue timing, and DAG trace."""

    __tablename__ = "scheduling_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    route_path: Mapped[str] = mapped_column(String(128), nullable=False)
    request_class: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    chain_id: Mapped[str] = mapped_column(String(24), nullable=False)
    policy_used: Mapped[str] = mapped_column(String(32), nullable=False, index=True)

    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    spoofing_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    queue_name: Mapped[str] = mapped_column(String(32), nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cpu_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.04)

    status: Mapped[str] = mapped_column(
        String(24), nullable=False, index=True
    )  # queued|dispatched|completed|deferred|rejected|expired|cancelled|failed
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    queue_wait_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    service_exec_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    end_to_end_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    target_sla_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    sla_met: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    provenance: Mapped[str] = mapped_column(String(24), nullable=False, default="simulated")

    trace_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    arrived_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SchedulingDecisionRecord(Base):
    """Per-request or batch scheduling policy decision audit entry."""

    __tablename__ = "scheduling_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    request_class: Mapped[str] = mapped_column(String(24), nullable=False)
    policy: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # admit_dispatch|defer|reject_overload|reject_expired|cancel
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    queue_depth_at_decision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class SchedulingQueueSnapshotRecord(Base):
    """Point-in-time queue depth and backpressure state snapshot."""

    __tablename__ = "scheduling_queue_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    queue_backend: Mapped[str] = mapped_column(String(24), nullable=False)
    total_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    overload_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    per_class_depth_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class SchedulingExperimentRecord(Base):
    """Persisted multi-policy or scenario scheduling benchmark run."""

    __tablename__ = "scheduling_experiments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    scenario: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    policy: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    repeat_seeds: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False)
    provenance: Mapped[str] = mapped_column(String(24), nullable=False, default="synthetic")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class SchedulingMetricRecord(Base):
    """Aggregated performance, SLA, and fairness metrics for a scheduling experiment."""

    __tablename__ = "scheduling_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scenario: Mapped[str] = mapped_column(String(48), nullable=False)
    policy: Mapped[str] = mapped_column(String(32), nullable=False, index=True)

    mean_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p99_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    mean_queue_wait_ms: Mapped[float] = mapped_column(Float, nullable=False)
    throughput_rps: Mapped[float] = mapped_column(Float, nullable=False)
    failure_rate: Mapped[float] = mapped_column(Float, nullable=False)
    timeout_rate: Mapped[float] = mapped_column(Float, nullable=False)
    admission_rejection_rate: Mapped[float] = mapped_column(Float, nullable=False)
    checkout_success_rate: Mapped[float] = mapped_column(Float, nullable=False)
    checkout_sla_violation_rate: Mapped[float] = mapped_column(Float, nullable=False)
    priority_satisfaction: Mapped[float] = mapped_column(Float, nullable=False)
    background_completion_rate: Mapped[float] = mapped_column(Float, nullable=False)
    starvation_incidents: Mapped[int] = mapped_column(Integer, nullable=False)
    jains_fairness_index: Mapped[float] = mapped_column(Float, nullable=False)
    scheduling_overhead_ms: Mapped[float] = mapped_column(Float, nullable=False)
    per_class_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    std_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
