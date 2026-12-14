"""SQLAlchemy ORM model for persisted historical monitoring snapshots."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class MonitoringSnapshotRecord(Base):
    """Timestamped cluster, node, pod, service, and chain telemetry snapshot."""

    __tablename__ = "monitoring_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
        index=True,
    )
    prometheus_reachable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    targets_up: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    targets_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    cluster_cpu_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    cluster_memory_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_rps: Mapped[float | None] = mapped_column(Float, nullable=True)
    mean_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p95_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_rate: Mapped[float | None] = mapped_column(Float, nullable=True)

    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
