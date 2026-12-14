"""Orchestration and persistence service for Phase 6 Load Forecasting Engine."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.forecasting.data_prep import (
    REQUEST_CLASSES,
    PreparedSeries,
    generate_synthetic_trace,
    load_actual_monitoring_series,
    split_series_chronological,
)
from app.forecasting.models import (
    ModelForecastResult,
    run_holt_winters,
    run_moving_average,
    run_sequence_model,
)
from app.models.forecasting import (
    ForecastEvaluationRecord,
    ForecastPointRecord,
    ForecastRunRecord,
)
from app.models.monitoring import MonitoringSnapshotRecord
from app.schemas.common import DataProvenance
from app.schemas.forecasting import (
    ForecastEvaluationOut,
    ForecastingOverviewOut,
    ForecastPointOut,
    ForecastRunOut,
    ForecastRunRequest,
    ForecastSeriesOut,
    LatestClassForecastOut,
)


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _eval_to_out(rec: ForecastEvaluationRecord) -> ForecastEvaluationOut:
    try:
        params = json.loads(rec.params_json or "{}")
    except json.JSONDecodeError:
        params = {}
    return ForecastEvaluationOut(
        run_id=rec.run_id,
        request_class=rec.request_class,
        model_name=rec.model_name,
        status=rec.status,
        rmse=rec.rmse,
        mae=rec.mae,
        mape_percent=rec.mape_percent,
        mape_zero_skipped=rec.mape_zero_skipped,
        params=params,
        reason=rec.reason,
        evaluated_at=_ensure_utc(rec.evaluated_at),
    )


def _run_to_out(db: Session, rec: ForecastRunRecord) -> ForecastRunOut:
    eval_rows = db.scalars(
        select(ForecastEvaluationRecord)
        .where(ForecastEvaluationRecord.run_id == rec.id)
        .order_by(ForecastEvaluationRecord.id.asc())
    ).all()
    return ForecastRunOut(
        id=rec.id,
        request_class=rec.request_class,
        data_source=rec.data_source,
        scenario=rec.scenario,
        data_provenance=DataProvenance(rec.data_provenance),
        horizon_steps=rec.horizon_steps,
        step_seconds=rec.step_seconds,
        seed=rec.seed,
        total_points=rec.total_points,
        train_points=rec.train_points,
        val_points=rec.val_points,
        test_points=rec.test_points,
        missing_points_filled=rec.missing_points_filled,
        best_model=rec.best_model,
        status=rec.status,
        note=rec.note,
        created_at=_ensure_utc(rec.created_at),
        evaluations=[_eval_to_out(e) for e in eval_rows],
    )


def _evaluate_model(
    model_name: str,
    split,
    horizon_steps: int,
    seed: int,
) -> ModelForecastResult:
    if model_name == "moving_average":
        return run_moving_average(split, horizon_steps=horizon_steps)
    if model_name == "holt_winters":
        return run_holt_winters(split, horizon_steps=horizon_steps)
    if model_name in ("gru", "lstm"):
        return run_sequence_model(model_name, split, horizon_steps=horizon_steps, seed=seed)
    return ModelForecastResult(
        model_name=model_name,
        status="failed",
        reason=f"Unsupported model '{model_name}'",
    )


def run_forecasting_pipeline(db: Session, req: ForecastRunRequest) -> list[ForecastRunOut]:
    """Prepare chronological series, train/evaluate models, and persist forecasts."""
    outputs: list[ForecastRunOut] = []

    for req_class in req.request_classes:
        run_id = f"fc-{uuid.uuid4().hex[:8]}"
        prepared: PreparedSeries | None = None
        note: str | None = None

        if req.source in ("auto", "actual_monitoring"):
            prepared = load_actual_monitoring_series(
                db, request_class=req_class, step_seconds=req.step_seconds
            )
            if prepared is None or len(prepared.values) < 12:
                avail = len(prepared.values) if prepared is not None else 0
                run_rec = ForecastRunRecord(
                    id=run_id,
                    request_class=req_class,
                    data_source="actual_monitoring",
                    scenario=req.scenario,
                    data_provenance=DataProvenance.UNAVAILABLE.value,
                    horizon_steps=req.horizon_steps,
                    step_seconds=req.step_seconds,
                    seed=req.seed,
                    total_points=avail,
                    status="insufficient_data",
                    config_json=json.dumps(req.model_dump()),
                    note=(
                        f"Only {avail} actual monitoring points available for '{req_class}' "
                        "(minimum 12 required for chronological train/val/test split). "
                        "Collect more monitoring snapshots or run with source='synthetic_trace'."
                    ),
                )
                db.add(run_rec)
                db.commit()
                outputs.append(_run_to_out(db, run_rec))
                continue
        else:
            prepared = generate_synthetic_trace(
                request_class=req_class,
                scenario=req.scenario,
                num_points=req.synthetic_points,
                step_seconds=req.step_seconds,
                seed=req.seed,
            )
            note = (
                f"Controlled synthetic trace ({req.scenario}, {req.synthetic_points} pts, "
                f"seed={req.seed}) for model validation."
            )

        split = split_series_chronological(prepared)
        results: list[ModelForecastResult] = [
            _evaluate_model(m, split, req.horizon_steps, req.seed) for m in req.models
        ]

        evaluated = [r for r in results if r.status == "evaluated" and r.metrics is not None]
        best_model = (
            min(evaluated, key=lambda r: r.metrics.rmse).model_name if evaluated else None
        )

        run_rec = ForecastRunRecord(
            id=run_id,
            request_class=req_class,
            data_source=prepared.data_source,
            scenario=req.scenario,
            data_provenance=prepared.data_provenance.value,
            horizon_steps=req.horizon_steps,
            step_seconds=req.step_seconds,
            seed=req.seed,
            total_points=len(prepared.values),
            train_points=len(split.train_y),
            val_points=len(split.val_y),
            test_points=len(split.test_y),
            missing_points_filled=prepared.missing_points_filled,
            best_model=best_model,
            status="completed",
            config_json=json.dumps(req.model_dump()),
            note=note,
        )
        db.add(run_rec)

        hist_ts = prepared.timestamps[: len(split.train_y) + len(split.val_y)]
        hist_y = prepared.values[: len(split.train_y) + len(split.val_y)]
        last_ts = prepared.timestamps[-1]

        for res in results:
            db.add(
                ForecastEvaluationRecord(
                    run_id=run_id,
                    request_class=req_class,
                    model_name=res.model_name,
                    status=res.status,
                    rmse=res.metrics.rmse if res.metrics else None,
                    mae=res.metrics.mae if res.metrics else None,
                    mape_percent=res.metrics.mape_percent if res.metrics else None,
                    mape_zero_skipped=res.metrics.mape_zero_skipped if res.metrics else 0,
                    params_json=json.dumps(res.params),
                    reason=res.reason,
                )
            )
            if res.status != "evaluated":
                continue

            step_idx = 0
            for ts, y_val in zip(hist_ts, hist_y, strict=True):
                split_name = "train" if step_idx < len(split.train_y) else "validation"
                db.add(
                    ForecastPointRecord(
                        run_id=run_id,
                        request_class=req_class,
                        model_name=res.model_name,
                        split=split_name,
                        step_index=step_idx,
                        timestamp=ts,
                        actual_rps=float(y_val),
                        predicted_rps=None,
                    )
                )
                step_idx += 1

            for ts, y_val, yhat in zip(
                split.test_ts, split.test_y, res.test_pred, strict=True
            ):
                db.add(
                    ForecastPointRecord(
                        run_id=run_id,
                        request_class=req_class,
                        model_name=res.model_name,
                        split="test",
                        step_index=step_idx,
                        timestamp=ts,
                        actual_rps=float(y_val),
                        predicted_rps=float(yhat),
                    )
                )
                step_idx += 1

            for h in range(req.horizon_steps):
                future_ts = last_ts + timedelta(seconds=(h + 1) * req.step_seconds)
                db.add(
                    ForecastPointRecord(
                        run_id=run_id,
                        request_class=req_class,
                        model_name=res.model_name,
                        split="future",
                        step_index=step_idx,
                        timestamp=future_ts,
                        actual_rps=None,
                        predicted_rps=float(res.future_pred[h]),
                        lower_95=float(res.future_lower_95[h]),
                        upper_95=float(res.future_upper_95[h]),
                    )
                )
                step_idx += 1

        db.commit()
        outputs.append(_run_to_out(db, run_rec))

    return outputs


def get_latest_run_for_class(
    db: Session, request_class: str, completed_only: bool = False
) -> ForecastRunRecord | None:
    stmt = select(ForecastRunRecord).where(ForecastRunRecord.request_class == request_class)
    if completed_only:
        stmt = stmt.where(ForecastRunRecord.status == "completed")
    return db.scalars(stmt.order_by(ForecastRunRecord.created_at.desc()).limit(1)).first()


def get_series_for_class(
    db: Session,
    request_class: str,
    model_name: str | None = None,
    run_id: str | None = None,
) -> ForecastSeriesOut | None:
    run_rec = (
        db.get(ForecastRunRecord, run_id)
        if run_id
        else get_latest_run_for_class(db, request_class, completed_only=True)
    )
    if run_rec is None:
        return None

    chosen_model = model_name or run_rec.best_model or "moving_average"
    eval_rec = db.scalars(
        select(ForecastEvaluationRecord).where(
            ForecastEvaluationRecord.run_id == run_rec.id,
            ForecastEvaluationRecord.model_name == chosen_model,
        )
    ).first()
    points = db.scalars(
        select(ForecastPointRecord)
        .where(
            ForecastPointRecord.run_id == run_rec.id,
            ForecastPointRecord.model_name == chosen_model,
        )
        .order_by(ForecastPointRecord.step_index.asc())
    ).all()

    return ForecastSeriesOut(
        run=_run_to_out(db, run_rec),
        model_name=chosen_model,
        evaluation=_eval_to_out(eval_rec) if eval_rec else None,
        points=[
            ForecastPointOut(
                step_index=p.step_index,
                timestamp=_ensure_utc(p.timestamp),
                split=p.split,
                actual_rps=p.actual_rps,
                predicted_rps=p.predicted_rps,
                lower_95=p.lower_95,
                upper_95=p.upper_95,
            )
            for p in points
        ],
    )


def get_forecasting_overview(db: Session) -> ForecastingOverviewOut:
    mon_count = db.scalar(select(func.count(MonitoringSnapshotRecord.id))) or 0

    latest_runs: list[ForecastRunOut] = []
    all_evals: list[ForecastEvaluationOut] = []
    for req_class in REQUEST_CLASSES:
        rec = get_latest_run_for_class(db, req_class, completed_only=False)
        if rec is not None:
            out = _run_to_out(db, rec)
            latest_runs.append(out)
            all_evals.extend(out.evaluations)

    history_rows = db.scalars(
        select(ForecastRunRecord).order_by(ForecastRunRecord.created_at.desc()).limit(25)
    ).all()
    history = [_run_to_out(db, r) for r in history_rows]

    freshness_age: float | None = None
    if latest_runs:
        newest = max(r.created_at for r in latest_runs)
        freshness_age = round((datetime.now(UTC) - newest).total_seconds(), 1)

    provenance = DataProvenance.UNAVAILABLE
    if latest_runs:
        provs = {r.data_provenance for r in latest_runs}
        if provs == {DataProvenance.ACTUAL}:
            provenance = DataProvenance.ACTUAL
        elif DataProvenance.SYNTHETIC in provs:
            provenance = DataProvenance.SYNTHETIC

    notes = [
        f"Persisted Prometheus monitoring snapshots available: {mon_count}.",
        (
            "Sequence models (GRU/LSTM) are gated at >=120 chronological samples "
            "to prevent overfitting."
        ),
    ]
    if mon_count < 12:
        notes.append(
            "Fewer than 12 actual monitoring snapshots exist; use 'synthetic_trace' for controlled "
            "flash-sale or gradual-drift validation until sufficient live telemetry accumulates."
        )

    return ForecastingOverviewOut(
        status="active" if latest_runs else "ready_no_runs",
        data_provenance=provenance,
        actual_monitoring_points_available=int(mon_count),
        freshness_age_sec=freshness_age,
        latest_runs=latest_runs,
        evaluations=all_evals,
        history=history,
        notes=notes,
    )


def get_latest_class_forecasts(db: Session) -> list[LatestClassForecastOut]:
    items: list[LatestClassForecastOut] = []
    for req_class in REQUEST_CLASSES:
        rec = get_latest_run_for_class(db, req_class, completed_only=True)
        if rec is None or not rec.best_model:
            continue
        eval_rec = db.scalars(
            select(ForecastEvaluationRecord).where(
                ForecastEvaluationRecord.run_id == rec.id,
                ForecastEvaluationRecord.model_name == rec.best_model,
            )
        ).first()
        future_pts = db.scalars(
            select(ForecastPointRecord)
            .where(
                ForecastPointRecord.run_id == rec.id,
                ForecastPointRecord.model_name == rec.best_model,
                ForecastPointRecord.split == "future",
            )
            .order_by(ForecastPointRecord.step_index.asc())
        ).all()
        preds = [p.predicted_rps for p in future_pts if p.predicted_rps is not None]
        items.append(
            LatestClassForecastOut(
                request_class=req_class,
                run_id=rec.id,
                best_model=rec.best_model,
                data_provenance=DataProvenance(rec.data_provenance),
                data_source=rec.data_source,
                horizon_steps=rec.horizon_steps,
                step_seconds=rec.step_seconds,
                next_rps=round(preds[0], 4) if preds else None,
                peak_predicted_rps=round(max(preds), 4) if preds else None,
                mean_predicted_rps=round(sum(preds) / len(preds), 4) if preds else None,
                rmse=eval_rec.rmse if eval_rec else None,
                generated_at=_ensure_utc(rec.created_at),
            )
        )
    return items
