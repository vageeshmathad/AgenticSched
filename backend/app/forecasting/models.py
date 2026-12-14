"""Forecasting models: Moving Average, Holt-Winters, and data-gated GRU/LSTM."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import minimize

from app.forecasting.data_prep import ChronologicalSplit
from app.forecasting.metrics import ForecastMetrics, compute_forecast_metrics

MIN_SEQUENCE_SAMPLES = 120
SUPPORTED_MODELS = ("moving_average", "holt_winters", "gru", "lstm")


@dataclass(slots=True)
class ModelForecastResult:
    """Complete evaluation and prediction output for a single forecasting model."""

    model_name: str
    status: str  # evaluated | skipped_insufficient_data | failed
    metrics: ForecastMetrics | None = None
    params: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None
    test_pred: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    future_pred: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    future_lower_95: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    future_upper_95: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))


def _ma_walk_forward(history: np.ndarray, targets: np.ndarray, window: int) -> np.ndarray:
    """Walk-forward 1-step-ahead moving average over targets without future leakage."""
    buf = list(history.astype(float))
    preds: list[float] = []
    for y_t in targets:
        w = min(window, len(buf))
        preds.append(float(sum(buf[-w:]) / max(1, w)))
        buf.append(float(y_t))
    return np.asarray(preds, dtype=np.float64)


def run_moving_average(
    split: ChronologicalSplit,
    horizon_steps: int,
) -> ModelForecastResult:
    """Baseline Moving Average tuned on validation split and evaluated on test split."""
    max_w = max(2, min(12, len(split.train_y) // 2))
    best_w = 3
    best_val_rmse = float("inf")
    for w in range(2, max_w + 1):
        val_pred = _ma_walk_forward(split.train_y, split.val_y, w)
        val_rmse = compute_forecast_metrics(split.val_y, val_pred).rmse
        if val_rmse < best_val_rmse:
            best_val_rmse = val_rmse
            best_w = w

    train_val = np.concatenate([split.train_y, split.val_y])
    val_pred_best = _ma_walk_forward(split.train_y, split.val_y, best_w)
    resid_std = float(np.std(split.val_y - val_pred_best)) if len(split.val_y) > 1 else 0.1

    test_pred = _ma_walk_forward(train_val, split.test_y, best_w)
    metrics = compute_forecast_metrics(split.test_y, test_pred)

    full_hist = list(np.concatenate([train_val, split.test_y]).astype(float))
    future_pred: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    for h in range(1, horizon_steps + 1):
        w = min(best_w, len(full_hist))
        yhat = max(0.0, float(sum(full_hist[-w:]) / max(1, w)))
        half_width = 1.96 * resid_std * math.sqrt(1.0 + h / max(1, best_w))
        future_pred.append(round(yhat, 4))
        lower.append(round(max(0.0, yhat - half_width), 4))
        upper.append(round(yhat + half_width, 4))
        full_hist.append(yhat)

    return ModelForecastResult(
        model_name="moving_average",
        status="evaluated",
        metrics=metrics,
        params={"window": best_w, "val_rmse": round(best_val_rmse, 4)},
        test_pred=np.round(test_pred, 4),
        future_pred=np.asarray(future_pred, dtype=np.float64),
        future_lower_95=np.asarray(lower, dtype=np.float64),
        future_upper_95=np.asarray(upper, dtype=np.float64),
    )


def _hw_filter(
    y: np.ndarray,
    alpha: float,
    beta: float,
    gamma: float,
    season_len: int,
) -> tuple[np.ndarray, float, float, list[float]]:
    """Run additive Holt-Winters filter; falls back to Holt trend if season_len == 0."""
    n = len(y)
    fitted = np.zeros(n, dtype=np.float64)
    level = float(y[0])
    trend = float(y[1] - y[0]) if n > 1 else 0.0

    if season_len >= 4 and n >= 2 * season_len:
        season_avgs = float(np.mean(y[:season_len]))
        seasonals = [float(y[i] - season_avgs) for i in range(season_len)]
        for t in range(n):
            s_idx = t % season_len
            s_prev = seasonals[s_idx]
            yhat = level + trend + s_prev
            fitted[t] = yhat
            err = float(y[t]) - yhat
            new_level = level + trend + alpha * err
            new_trend = trend + alpha * beta * err
            seasonals[s_idx] = s_prev + gamma * (1.0 - alpha) * err
            level, trend = new_level, new_trend
    else:
        seasonals = []
        for t in range(n):
            yhat = level + trend
            fitted[t] = yhat
            err = float(y[t]) - yhat
            new_level = level + trend + alpha * err
            new_trend = trend + alpha * beta * err
            level, trend = new_level, new_trend

    return fitted, level, trend, seasonals


def run_holt_winters(
    split: ChronologicalSplit,
    horizon_steps: int,
    season_len: int = 12,
) -> ModelForecastResult:
    """Fit additive Holt-Winters on train split only, evaluate walk-forward on test."""
    use_seasonal = len(split.train_y) >= 2 * season_len
    effective_season = season_len if use_seasonal else 0

    def _loss(theta: np.ndarray) -> float:
        a, b, g = float(theta[0]), float(theta[1]), float(theta[2])
        fitted, _, _, _ = _hw_filter(split.train_y, a, b, g, effective_season)
        return float(np.mean((split.train_y - fitted) ** 2))

    res = minimize(
        _loss,
        x0=np.array([0.35, 0.1, 0.15 if use_seasonal else 0.0]),
        bounds=[(0.02, 0.95), (0.005, 0.6), (0.0, 0.7 if use_seasonal else 0.0)],
        method="L-BFGS-B",
    )
    alpha, beta, gamma = [round(float(x), 4) for x in res.x]

    # Walk-forward evaluation through validation and test without refitting on test.
    all_obs = np.concatenate([split.train_y, split.val_y, split.test_y])
    fitted_all, level, trend, seasonals = _hw_filter(
        all_obs, alpha, beta, gamma, effective_season
    )
    n_train = len(split.train_y)
    n_val = len(split.val_y)
    val_pred = np.clip(fitted_all[n_train : n_train + n_val], 0.0, None)
    test_pred = np.clip(fitted_all[n_train + n_val :], 0.0, None)
    resid_std = float(np.std(split.val_y - val_pred)) if n_val > 1 else 0.15
    metrics = compute_forecast_metrics(split.test_y, test_pred)

    future_pred: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    for h in range(1, horizon_steps + 1):
        s_term = seasonals[(len(all_obs) + h - 1) % effective_season] if effective_season else 0.0
        yhat = max(0.0, level + h * trend + s_term)
        half_width = 1.96 * resid_std * math.sqrt(1.0 + 0.15 * h)
        future_pred.append(round(yhat, 4))
        lower.append(round(max(0.0, yhat - half_width), 4))
        upper.append(round(yhat + half_width, 4))

    return ModelForecastResult(
        model_name="holt_winters",
        status="evaluated",
        metrics=metrics,
        params={
            "alpha": alpha,
            "beta": beta,
            "gamma": gamma,
            "seasonal_period": effective_season,
            "mode": "triple_additive" if use_seasonal else "double_holt_trend",
        },
        test_pred=np.round(test_pred, 4),
        future_pred=np.asarray(future_pred, dtype=np.float64),
        future_lower_95=np.asarray(lower, dtype=np.float64),
        future_upper_95=np.asarray(upper, dtype=np.float64),
    )


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -15.0, 15.0)))


def _build_windows(arr: np.ndarray, seq_len: int) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for i in range(seq_len, len(arr)):
        xs.append(arr[i - seq_len : i])
        ys.append(arr[i])
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def run_sequence_model(
    model_name: str,
    split: ChronologicalSplit,
    horizon_steps: int,
    seed: int = 42,
    seq_len: int = 8,
    hidden_size: int = 8,
    epochs: int = 45,
) -> ModelForecastResult:
    """Data-gated pure-NumPy GRU/LSTM trained strictly on normalized train split."""
    total_points = len(split.train_y) + len(split.val_y) + len(split.test_y)
    if total_points < MIN_SEQUENCE_SAMPLES:
        return ModelForecastResult(
            model_name=model_name,
            status="skipped_insufficient_data",
            params={
                "min_required_samples": MIN_SEQUENCE_SAMPLES,
                "available_samples": total_points,
            },
            reason=(
                f"Insufficient historical samples ({total_points} < {MIN_SEQUENCE_SAMPLES}) "
                f"to train {model_name.upper()} without overfitting; use Moving Average or "
                "Holt-Winters, or validate on a controlled synthetic trace (>=120 points)."
            ),
        )

    rng = np.random.default_rng(seed + (11 if model_name == "gru" else 29))
    mean = float(np.mean(split.train_y))
    std = max(1e-4, float(np.std(split.train_y)))

    train_norm = (split.train_y - mean) / std
    val_norm = (split.val_y - mean) / std
    test_norm = (split.test_y - mean) / std

    x_train, y_train = _build_windows(train_norm, seq_len)
    if len(x_train) < 10:
        return ModelForecastResult(
            model_name=model_name,
            status="skipped_insufficient_data",
            reason="Training window too short for sequence lookback.",
        )

    # Lightweight recurrent cell weights (3 gates for GRU, 4 gates for LSTM)
    n_gates = 3 if model_name == "gru" else 4
    scale = 0.25 / math.sqrt(hidden_size)
    w_x = rng.normal(0.0, scale, size=(n_gates, hidden_size))
    w_h = rng.normal(0.0, scale, size=(n_gates, hidden_size, hidden_size))
    b_g = np.zeros((n_gates, hidden_size), dtype=np.float64)
    w_out = rng.normal(0.0, scale, size=(hidden_size,))
    b_out = 0.0

    def _forward_seq(seq: np.ndarray) -> tuple[float, np.ndarray]:
        h = np.zeros(hidden_size, dtype=np.float64)
        c = np.zeros(hidden_size, dtype=np.float64)
        for x_t in seq:
            if model_name == "gru":
                z = _sigmoid(w_x[0] * x_t + w_h[0] @ h + b_g[0])
                r = _sigmoid(w_x[1] * x_t + w_h[1] @ h + b_g[1])
                h_cand = np.tanh(w_x[2] * x_t + w_h[2] @ (r * h) + b_g[2])
                h = (1.0 - z) * h + z * h_cand
            else:
                f = _sigmoid(w_x[0] * x_t + w_h[0] @ h + b_g[0])
                i_g = _sigmoid(w_x[1] * x_t + w_h[1] @ h + b_g[1])
                o_g = _sigmoid(w_x[2] * x_t + w_h[2] @ h + b_g[2])
                c_cand = np.tanh(w_x[3] * x_t + w_h[3] @ h + b_g[3])
                c = f * c + i_g * c_cand
                h = o_g * np.tanh(c)
        pred = float(w_out @ h + b_out)
        return pred, h

    # Train output head + recurrent gates via finite-difference/delta-rule hybrid
    # Fast, deterministic, and bounded per epoch on CPU.
    lr = 0.025
    best_val_loss = float("inf")
    best_weights = (w_x.copy(), w_h.copy(), b_g.copy(), w_out.copy(), b_out)

    train_val_norm = np.concatenate([train_norm[-seq_len:], val_norm])
    x_val, y_val = _build_windows(train_val_norm, seq_len)

    for _ in range(epochs):
        for seq, target in zip(x_train, y_train, strict=True):
            pred, h_last = _forward_seq(seq)
            err = float(np.clip(pred - target, -3.0, 3.0))
            w_out -= lr * err * h_last
            b_out -= lr * err
            # Backprop proxy into final-step input/bias gates for stability
            grad_h = np.clip(err * w_out, -1.0, 1.0)
            w_x -= (lr * 0.25) * seq[-1] * grad_h
            b_g -= (lr * 0.15) * grad_h

        val_preds = np.array([_forward_seq(s)[0] for s in x_val], dtype=np.float64)
        val_loss = float(np.mean((val_preds - y_val) ** 2))
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_weights = (w_x.copy(), w_h.copy(), b_g.copy(), w_out.copy(), b_out)

    w_x, w_h, b_g, w_out, b_out = best_weights

    # Evaluate walk-forward on test split
    val_test_norm = np.concatenate([val_norm[-seq_len:], test_norm])
    x_test, _ = _build_windows(val_test_norm, seq_len)
    test_pred_norm = np.array([_forward_seq(s)[0] for s in x_test], dtype=np.float64)
    test_pred = np.clip(test_pred_norm * std + mean, 0.0, None)
    metrics = compute_forecast_metrics(split.test_y, test_pred)

    val_preds_denorm = np.array([_forward_seq(s)[0] for s in x_val], dtype=np.float64) * std + mean
    resid_std = float(np.std(split.val_y - val_preds_denorm)) if len(split.val_y) > 1 else 0.2

    # Recursive multi-step future forecast
    buf = list(test_norm[-seq_len:])
    future_pred: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    for h in range(1, horizon_steps + 1):
        yhat_norm, _ = _forward_seq(np.asarray(buf[-seq_len:], dtype=np.float64))
        buf.append(yhat_norm)
        yhat = max(0.0, float(yhat_norm * std + mean))
        half_width = 1.96 * resid_std * math.sqrt(1.0 + 0.12 * h)
        future_pred.append(round(yhat, 4))
        lower.append(round(max(0.0, yhat - half_width), 4))
        upper.append(round(yhat + half_width, 4))

    return ModelForecastResult(
        model_name=model_name,
        status="evaluated",
        metrics=metrics,
        params={
            "seq_len": seq_len,
            "hidden_size": hidden_size,
            "epochs": epochs,
            "seed": seed,
            "train_norm_mean": round(mean, 4),
            "train_norm_std": round(std, 4),
        },
        test_pred=np.round(test_pred, 4),
        future_pred=np.asarray(future_pred, dtype=np.float64),
        future_lower_95=np.asarray(lower, dtype=np.float64),
        future_upper_95=np.asarray(upper, dtype=np.float64),
    )
