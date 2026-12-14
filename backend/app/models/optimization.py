"""SQLAlchemy ORM models for Phase 7 Mathematical Optimization Engine."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class OptimizationRunRecord(Base):
    """Persisted optimization experiment configuration, snapshots, and summary."""

    __tablename__ = "optimization_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    scenario: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    data_source: Mapped[str] = mapped_column(String(32), nullable=False)
    data_provenance: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    feasible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    population_size: Mapped[int] = mapped_column(Integer, nullable=False, default=40)
    generations: Mapped[int] = mapped_column(Integer, nullable=False, default=35)
    runtime_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pareto_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    recommendation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    baselines_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    infeasibility_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
        index=True,
    )


class OptimizationSolutionRecord(Base):
    """Individual Pareto-optimal or baseline placement solution belonging to a run."""

    __tablename__ = "optimization_solutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    solution_key: Mapped[str] = mapped_column(String(48), nullable=False)
    source_algorithm: Mapped[str] = mapped_column(String(32), nullable=False)
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_pareto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    feasible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    j_sla: Mapped[float] = mapped_column(Float, nullable=False)
    j_intf: Mapped[float] = mapped_column(Float, nullable=False)
    j_bal: Mapped[float] = mapped_column(Float, nullable=False)
    j_cost: Mapped[float] = mapped_column(Float, nullable=False)
    j_mig: Mapped[float] = mapped_column(Float, nullable=False)

    checkout_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    sla_violation_rate: Mapped[float] = mapped_column(Float, nullable=False)
    total_replicas: Mapped[int] = mapped_column(Integer, nullable=False)
    total_migrations: Mapped[int] = mapped_column(Integer, nullable=False)
    interference_coverage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
