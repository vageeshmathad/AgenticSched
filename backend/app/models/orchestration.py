"""SQLAlchemy ORM models for Phase 11 Adaptive Scheduling Orchestration."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class OrchestrationCycleRecord(Base):
    """Persisted 15-stage closed-loop orchestration cycle."""

    __tablename__ = "orchestration_cycles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scenario: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    control_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running", index=True)
    current_stage: Mapped[str] = mapped_column(String(48), nullable=False, default="observe")

    stages_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    pre_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    post_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    outcome_comparison_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    workload_confounder_detected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    decision_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recommendation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    execution_plan_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    execution_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    last_heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    lease_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OrchestrationExperimentRecord(Base):
    """Persisted comparative experiment across 4 orchestration strategies."""

    __tablename__ = "orchestration_experiments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    scenario: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    repeat_seeds: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False)
    provenance: Mapped[str] = mapped_column(String(24), nullable=False, default="synthetic")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class OrchestrationBenchmarkMetricRecord(Base):
    """Mean/std strategy comparison row for Phase 11 experimental validation."""

    __tablename__ = "orchestration_benchmark_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scenario: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy: Mapped[str] = mapped_column(String(40), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)

    checkout_success_mean: Mapped[float] = mapped_column(Float, nullable=False)
    checkout_success_std: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p95_latency_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_std_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p99_latency_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    sla_violation_rate_mean: Mapped[float] = mapped_column(Float, nullable=False)
    throughput_rps_mean: Mapped[float] = mapped_column(Float, nullable=False)
    jains_fairness_mean: Mapped[float] = mapped_column(Float, nullable=False)
    starvation_incidents_mean: Mapped[float] = mapped_column(Float, nullable=False)
    resource_efficiency_score: Mapped[float] = mapped_column(Float, nullable=False)
    interference_score: Mapped[float] = mapped_column(Float, nullable=False)
    scaling_actions_count: Mapped[float] = mapped_column(Float, nullable=False)
    execution_overhead_ms: Mapped[float] = mapped_column(Float, nullable=False)
    stability_score: Mapped[float] = mapped_column(Float, nullable=False)
    rollback_count: Mapped[float] = mapped_column(Float, nullable=False)
    submitted_count_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    completed_count_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    dropped_count_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    expired_count_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    failed_count_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    completion_rate_mean: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    oscillation_events_count: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
