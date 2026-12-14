"""SQLAlchemy ORM models for Phase 5 Interference Measurement Engine."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class InterferenceExperimentRecord(Base):
    """Controlled profiling experiment run."""

    __tablename__ = "interference_experiments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    target_node: Mapped[str] = mapped_column(String(120), nullable=False)
    targets_json: Mapped[str] = mapped_column(Text, nullable=False)
    interferers_json: Mapped[str] = mapped_column(Text, nullable=False)
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    measure_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    warmup_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    cooldown_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    intensity: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    pairs_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pairs_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InterferencePairMeasurementRecord(Base):
    """Individual isolated vs co-located measurement for pair (target_a, interferer_b)."""

    __tablename__ = "interference_pair_measurements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("interference_experiments.id"), nullable=False, index=True
    )
    target_service: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    interferer: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    node_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)

    t_a_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_a_median_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_a_p95_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_a_std_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    throughput_a_rps: Mapped[float] = mapped_column(Float, nullable=False)

    t_ab_mean_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_ab_median_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_ab_p95_ms: Mapped[float] = mapped_column(Float, nullable=False)
    t_ab_std_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    throughput_ab_rps: Mapped[float] = mapped_column(Float, nullable=False)

    s_ab: Mapped[float] = mapped_column(Float, nullable=False)
    s_ba: Mapped[float | None] = mapped_column(Float, nullable=True)

    cpu_a_cores: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpu_ab_cores: Mapped[float | None] = mapped_column(Float, nullable=True)
    mem_a_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    mem_ab_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    throttled_ratio_ab: Mapped[float | None] = mapped_column(Float, nullable=True)
    failure_rate_a: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    failure_rate_ab: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    background_cpu_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class InterferenceMatrixCellRecord(Base):
    """Persistent asymmetric interference matrix entry S[target][interferer]."""

    __tablename__ = "interference_matrix_cells"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_service: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    interferer: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    offline_s_ab: Mapped[float | None] = mapped_column(Float, nullable=True)
    online_s_ab: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    std_dev: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class InterferenceEwmaHistoryRecord(Base):
    """Audit log of online EWMA interference updates (accepted and rejected)."""

    __tablename__ = "interference_ewma_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_service: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    interferer: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_estimate: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_s_ab: Mapped[float] = mapped_column(Float, nullable=False)
    new_estimate: Mapped[float | None] = mapped_column(Float, nullable=True)
    lambda_val: Mapped[float] = mapped_column(Float, nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class PerformanceResourceSampleRecord(Base):
    """Measured CPU allocation vs throughput and latency operating point."""

    __tablename__ = "perf_resource_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cpu_cores: Mapped[float] = mapped_column(Float, nullable=False)
    request_rate_rps: Mapped[float] = mapped_column(Float, nullable=False)
    throughput_rps: Mapped[float] = mapped_column(Float, nullable=False)
    mean_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="measured")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
