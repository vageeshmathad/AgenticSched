"""SQLAlchemy ORM models for Phase 6 Load Forecasting Engine."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ForecastRunRecord(Base):
    """Persisted forecasting training & evaluation run for a request class."""

    __tablename__ = "forecast_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    request_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    scenario: Mapped[str] = mapped_column(String(64), nullable=False)
    data_provenance: Mapped[str] = mapped_column(String(24), nullable=False)
    horizon_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    step_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)

    total_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    train_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    val_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    test_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_points_filled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    best_model: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
        index=True,
    )


class ForecastEvaluationRecord(Base):
    """Persisted model evaluation metrics (RMSE, MAE, MAPE) per run."""

    __tablename__ = "forecast_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    request_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    model_name: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    mape_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    mape_zero_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    params_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )


class ForecastPointRecord(Base):
    """Persisted actual vs predicted time-series points and 95% confidence bounds."""

    __tablename__ = "forecast_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    request_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    model_name: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    split: Mapped[str] = mapped_column(String(16), nullable=False)  # history|test|future
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_rps: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_rps: Mapped[float | None] = mapped_column(Float, nullable=True)
    lower_95: Mapped[float | None] = mapped_column(Float, nullable=True)
    upper_95: Mapped[float | None] = mapped_column(Float, nullable=True)
