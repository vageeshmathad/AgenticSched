"""Forecast accuracy metrics with safe zero-traffic MAPE handling."""

import math
from dataclasses import dataclass

import numpy as np


@dataclass(slots=True)
class ForecastMetrics:
    """Standardized error metrics for chronological evaluation."""

    rmse: float
    mae: float
    mape_percent: float | None
    mape_zero_skipped: int


def compute_forecast_metrics(
    y_true: np.ndarray | list[float],
    y_pred: np.ndarray | list[float],
    min_actual_for_mape: float = 1e-3,
) -> ForecastMetrics:
    """Compute RMSE, MAE, and zero-guarded MAPE on aligned arrays."""
    actual = np.asarray(y_true, dtype=np.float64)
    pred = np.asarray(y_pred, dtype=np.float64)
    if actual.shape != pred.shape or actual.size == 0:
        raise ValueError("y_true and y_pred must be non-empty arrays of identical shape")

    err = pred - actual
    rmse = float(math.sqrt(float(np.mean(err**2))))
    mae = float(np.mean(np.abs(err)))

    valid_mask = np.abs(actual) >= min_actual_for_mape
    zero_skipped = int(actual.size - int(np.sum(valid_mask)))
    if int(np.sum(valid_mask)) == 0:
        mape_percent: float | None = None
    else:
        ape = np.abs(err[valid_mask]) / np.abs(actual[valid_mask])
        mape_percent = float(np.mean(ape) * 100.0)

    return ForecastMetrics(
        rmse=round(rmse, 4),
        mae=round(mae, 4),
        mape_percent=round(mape_percent, 4) if mape_percent is not None else None,
        mape_zero_skipped=zero_skipped,
    )
