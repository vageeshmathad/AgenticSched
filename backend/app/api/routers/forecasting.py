"""Typed FastAPI router for Phase 6 Load Forecasting Engine."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.forecasting.service import (
    get_forecasting_overview,
    get_latest_class_forecasts,
    get_series_for_class,
    run_forecasting_pipeline,
)
from app.schemas.common import DataProvenance, ModuleStatusResponse
from app.schemas.forecasting import (
    ForecastEvaluationOut,
    ForecastingOverviewOut,
    ForecastRunOut,
    ForecastRunRequest,
    ForecastSeriesOut,
    LatestClassForecastOut,
    RequestClassLiteral,
)

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/forecasting", tags=["Load Forecasting"])


@router.get("/status", response_model=ModuleStatusResponse)
def get_forecasting_status(db: DbSession) -> ModuleStatusResponse:
    overview = get_forecasting_overview(db)
    return ModuleStatusResponse(
        module="forecasting",
        title="Load Forecasting Engine",
        target_phase=6,
        status=overview.status,
        data_provenance=overview.data_provenance
        if overview.latest_runs
        else DataProvenance.ACTUAL,
        message=(
            f"Phase 6 Load Forecasting Engine active ({len(overview.latest_runs)} request classes "
            f"evaluated; {overview.actual_monitoring_points_available} monitoring snapshots)."
        ),
        planned_capabilities=[
            "Per-request-class arrival rate prediction (login, browse, cart, checkout, background)",
            "Moving Average baseline, Holt-Winters, and data-gated GRU/LSTM",
            "Chronological train/val/test evaluation with RMSE, MAE, and zero-safe MAPE",
        ],
        items=[],
    )


@router.get("/overview", response_model=ForecastingOverviewOut)
def forecasting_overview(db: DbSession) -> ForecastingOverviewOut:
    return get_forecasting_overview(db)


@router.post("/run", response_model=list[ForecastRunOut])
def trigger_forecasting_run(
    payload: ForecastRunRequest,
    db: DbSession,
) -> list[ForecastRunOut]:
    return run_forecasting_pipeline(db, payload)


@router.get("/series/{request_class}", response_model=ForecastSeriesOut)
def forecasting_series(
    request_class: RequestClassLiteral,
    db: DbSession,
    model_name: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
) -> ForecastSeriesOut:
    series = get_series_for_class(
        db, request_class=request_class, model_name=model_name, run_id=run_id
    )
    if series is None:
        raise HTTPException(
            status_code=404,
            detail=f"No completed forecast run found for request class '{request_class}'.",
        )
    return series


@router.get("/models/comparison", response_model=list[ForecastEvaluationOut])
def forecasting_model_comparison(db: DbSession) -> list[ForecastEvaluationOut]:
    return get_forecasting_overview(db).evaluations


@router.get("/history", response_model=list[ForecastRunOut])
def forecasting_history(db: DbSession) -> list[ForecastRunOut]:
    return get_forecasting_overview(db).history


@router.get("/latest", response_model=list[LatestClassForecastOut])
def forecasting_latest(db: DbSession) -> list[LatestClassForecastOut]:
    return get_latest_class_forecasts(db)
