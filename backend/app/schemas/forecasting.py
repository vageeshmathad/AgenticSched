"""Typed Pydantic contracts for Phase 6 Load Forecasting Engine."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

RequestClassLiteral = Literal["login", "browse", "cart", "checkout", "background"]
ForecastSourceLiteral = Literal["auto", "actual_monitoring", "synthetic_trace"]
ForecastScenarioLiteral = Literal["steady", "flash_sale", "gradual_drift", "high_checkout"]
ForecastModelLiteral = Literal["moving_average", "holt_winters", "gru", "lstm"]


class ForecastRunRequest(BaseModel):
    """Parameters to trigger forecasting across one or all request classes."""

    request_classes: list[RequestClassLiteral] = Field(
        default_factory=lambda: ["login", "browse", "cart", "checkout", "background"],
        min_length=1,
    )
    source: ForecastSourceLiteral = "auto"
    scenario: ForecastScenarioLiteral = "steady"
    horizon_steps: int = Field(default=12, ge=1, le=48)
    step_seconds: int = Field(default=30, ge=10, le=300)
    synthetic_points: int = Field(default=180, ge=30, le=360)
    seed: int = Field(default=42, ge=0, le=999999)
    models: list[ForecastModelLiteral] = Field(
        default_factory=lambda: ["moving_average", "holt_winters", "gru", "lstm"],
        min_length=1,
    )


class ForecastEvaluationOut(BaseModel):
    """Model evaluation summary for one run and model."""

    run_id: str
    request_class: str
    model_name: str
    status: str
    rmse: float | None = None
    mae: float | None = None
    mape_percent: float | None = None
    mape_zero_skipped: int = 0
    params: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    evaluated_at: datetime


class ForecastPointOut(BaseModel):
    """Single point in an actual-vs-predicted time series."""

    step_index: int
    timestamp: datetime
    split: str
    actual_rps: float | None = None
    predicted_rps: float | None = None
    lower_95: float | None = None
    upper_95: float | None = None


class ForecastRunOut(BaseModel):
    """Summary of a persisted forecasting run."""

    id: str
    request_class: str
    data_source: str
    scenario: str
    data_provenance: DataProvenance
    horizon_steps: int
    step_seconds: int
    seed: int
    total_points: int
    train_points: int
    val_points: int
    test_points: int
    missing_points_filled: int
    best_model: str | None = None
    status: str
    note: str | None = None
    created_at: datetime
    evaluations: list[ForecastEvaluationOut] = Field(default_factory=list)


class ForecastSeriesOut(BaseModel):
    """Time series and future horizon predictions for a request class + model."""

    run: ForecastRunOut
    model_name: str
    evaluation: ForecastEvaluationOut | None = None
    points: list[ForecastPointOut] = Field(default_factory=list)


class LatestClassForecastOut(BaseModel):
    """Compact next-horizon forecast per request class for Optimizer & Agentic AI."""

    request_class: str
    run_id: str
    best_model: str | None = None
    data_provenance: DataProvenance
    data_source: str
    horizon_steps: int
    step_seconds: int
    next_rps: float | None = None
    peak_predicted_rps: float | None = None
    mean_predicted_rps: float | None = None
    rmse: float | None = None
    generated_at: datetime


class ForecastingOverviewOut(BaseModel):
    """Complete Load Forecasting dashboard payload."""

    status: str
    data_provenance: DataProvenance
    actual_monitoring_points_available: int
    freshness_age_sec: float | None = None
    latest_runs: list[ForecastRunOut] = Field(default_factory=list)
    evaluations: list[ForecastEvaluationOut] = Field(default_factory=list)
    history: list[ForecastRunOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
