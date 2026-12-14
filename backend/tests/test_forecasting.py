"""Phase 6 Load Forecasting Engine unit and API integration tests."""

import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.forecasting.data_prep import (
    PreparedSeries,
    resample_regular_grid,
    split_series_chronological,
)
from app.forecasting.metrics import compute_forecast_metrics
from app.models.monitoring import MonitoringSnapshotRecord
from app.schemas.common import DataProvenance


def test_mape_zero_guard_and_chronological_no_leakage() -> None:
    metrics_partial_zero = compute_forecast_metrics([0.0, 10.0, 20.0], [1.0, 12.0, 18.0])
    assert metrics_partial_zero.mape_zero_skipped == 1
    assert metrics_partial_zero.mape_percent is not None
    assert abs(metrics_partial_zero.mape_percent - 15.0) < 1e-3

    metrics_all_zero = compute_forecast_metrics([0.0, 0.0], [0.5, 0.2])
    assert metrics_all_zero.mape_zero_skipped == 2
    assert metrics_all_zero.mape_percent is None

    start = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    series = PreparedSeries(
        request_class="checkout",
        timestamps=[start + timedelta(seconds=30 * i) for i in range(40)],
        values=__import__("numpy").arange(40, dtype=float),
        step_seconds=30,
        missing_points_filled=0,
        data_source="unit_test",
        data_provenance=DataProvenance.SYNTHETIC,
    )
    split = split_series_chronological(series)
    assert split.train_ts[-1] < split.val_ts[0]
    assert split.val_ts[-1] < split.test_ts[0]
    assert split.train_y[-1] < split.val_y[0] < split.test_y[0]


def test_causal_resampling_and_actual_monitoring_forecast(test_client: TestClient) -> None:
    t0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    raw = [(t0, 2.0), (t0 + timedelta(seconds=90), 8.0)]
    resampled = resample_regular_grid(
        request_class="checkout",
        raw_points=raw,
        step_seconds=30,
        data_source="actual_monitoring",
        data_provenance=DataProvenance.ACTUAL,
    )
    # Gap at +30s and +60s must carry forward 2.0, never leak future 8.0
    assert resampled.missing_points_filled == 2
    assert list(resampled.values) == [2.0, 2.0, 2.0, 8.0]

    # Insufficient actual snapshots initially -> honest insufficient_data
    empty_resp = test_client.post(
        "/api/v1/forecasting/run",
        json={"request_classes": ["checkout"], "source": "actual_monitoring"},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()[0]["status"] == "insufficient_data"
    assert empty_resp.json()[0]["data_provenance"] == "unavailable"

    # Seed 18 actual monitoring snapshots in overridden test DB and verify actual forecast runs
    db_gen = test_client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        for i in range(18):
            payload = {
                "chains": [
                    {"chain": "checkout", "rps": round(3.0 + 0.2 * i, 2)},
                    {"chain": "browse", "rps": round(10.0 + 0.3 * i, 2)},
                ]
            }
            db.add(
                MonitoringSnapshotRecord(
                    recorded_at=t0 + timedelta(seconds=30 * i),
                    prometheus_reachable=True,
                    targets_up=31,
                    targets_total=31,
                    payload_json=json.dumps(payload),
                )
            )
        db.commit()
    finally:
        db.close()

    actual_resp = test_client.post(
        "/api/v1/forecasting/run",
        json={
            "request_classes": ["checkout"],
            "source": "actual_monitoring",
            "horizon_steps": 6,
            "models": ["moving_average", "holt_winters", "gru"],
        },
    )
    assert actual_resp.status_code == 200
    run = actual_resp.json()[0]
    assert run["status"] == "completed"
    assert run["data_provenance"] == "actual"
    eval_by_model = {e["model_name"]: e for e in run["evaluations"]}
    assert eval_by_model["moving_average"]["status"] == "evaluated"
    assert eval_by_model["holt_winters"]["status"] == "evaluated"
    # Only 18 samples -> GRU gated as skipped_insufficient_data
    assert eval_by_model["gru"]["status"] == "skipped_insufficient_data"


def test_synthetic_flash_sale_and_all_five_classes_end_to_end(test_client: TestClient) -> None:
    resp = test_client.post(
        "/api/v1/forecasting/run",
        json={
            "request_classes": ["login", "browse", "cart", "checkout", "background"],
            "source": "synthetic_trace",
            "scenario": "flash_sale",
            "horizon_steps": 10,
            "step_seconds": 30,
            "synthetic_points": 150,
            "seed": 77,
            "models": ["moving_average", "holt_winters", "gru", "lstm"],
        },
    )
    assert resp.status_code == 200
    runs = resp.json()
    assert len(runs) == 5
    for run in runs:
        assert run["status"] == "completed"
        assert run["data_provenance"] == "synthetic"
        assert run["best_model"] in {"moving_average", "holt_winters", "gru", "lstm"}
        assert len(run["evaluations"]) == 4
        assert all(ev["status"] == "evaluated" for ev in run["evaluations"])

    overview = test_client.get("/api/v1/forecasting/overview").json()
    assert overview["status"] == "active"
    assert len(overview["latest_runs"]) == 5
    assert len(overview["evaluations"]) >= 20

    series_resp = test_client.get("/api/v1/forecasting/series/checkout?model_name=holt_winters")
    assert series_resp.status_code == 200
    series = series_resp.json()
    future_pts = [p for p in series["points"] if p["split"] == "future"]
    assert len(future_pts) == 10
    assert all(p["lower_95"] is not None and p["upper_95"] is not None for p in future_pts)

    latest = test_client.get("/api/v1/forecasting/latest").json()
    assert len(latest) == 5
    status = test_client.get("/api/v1/forecasting/status").json()
    assert status["status"] == "active"
