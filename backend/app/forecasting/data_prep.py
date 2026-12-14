"""Chronological time-series preparation, resampling, and synthetic trace generation."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.monitoring import MonitoringSnapshotRecord
from app.schemas.common import DataProvenance

REQUEST_CLASSES = ("login", "browse", "cart", "checkout", "background")

_SYNTHETIC_BASE_RPS: dict[str, float] = {
    "login": 4.5,
    "browse": 14.0,
    "cart": 6.0,
    "checkout": 3.5,
    "background": 2.0,
}


@dataclass(slots=True)
class PreparedSeries:
    """Chronologically ordered, regularly sampled arrival-rate series."""

    request_class: str
    timestamps: list[datetime]
    values: np.ndarray
    step_seconds: int
    missing_points_filled: int
    data_source: str
    data_provenance: DataProvenance


@dataclass(slots=True)
class ChronologicalSplit:
    """Leakage-free train / validation / test split."""

    train_ts: list[datetime]
    train_y: np.ndarray
    val_ts: list[datetime]
    val_y: np.ndarray
    test_ts: list[datetime]
    test_y: np.ndarray


def load_actual_monitoring_series(
    db: Session,
    request_class: str,
    step_seconds: int = 30,
    limit: int = 1000,
) -> PreparedSeries | None:
    """Extract and regularly resample per-class RPS from persisted monitoring snapshots."""
    rows = db.scalars(
        select(MonitoringSnapshotRecord)
        .order_by(MonitoringSnapshotRecord.recorded_at.asc())
        .limit(limit)
    ).all()

    raw_points: list[tuple[datetime, float]] = []
    for row in rows:
        try:
            payload = json.loads(row.payload_json or "{}")
        except json.JSONDecodeError:
            continue
        chains = payload.get("chains") or []
        matched_rps: float | None = None
        for chain in chains:
            if str(chain.get("chain", "")).lower() == request_class:
                val = chain.get("rps")
                if val is not None and math.isfinite(float(val)):
                    matched_rps = max(0.0, float(val))
                break
        if matched_rps is not None:
            ts = row.recorded_at
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            raw_points.append((ts, matched_rps))

    if len(raw_points) < 2:
        return None

    return resample_regular_grid(
        request_class=request_class,
        raw_points=raw_points,
        step_seconds=step_seconds,
        data_source="actual_monitoring",
        data_provenance=DataProvenance.ACTUAL,
    )


def resample_regular_grid(
    request_class: str,
    raw_points: list[tuple[datetime, float]],
    step_seconds: int,
    data_source: str,
    data_provenance: DataProvenance,
) -> PreparedSeries:
    """Resample irregular timestamps onto a regular grid using causal last-value carry-forward."""
    ordered = sorted(raw_points, key=lambda item: item[0])
    start_ts = ordered[0][0]
    end_ts = ordered[-1][0]
    total_span = max(step_seconds, int((end_ts - start_ts).total_seconds()))
    num_steps = min(2000, max(2, total_span // step_seconds + 1))

    buckets: dict[int, list[float]] = {}
    for ts, val in ordered:
        idx = int((ts - start_ts).total_seconds() // step_seconds)
        idx = max(0, min(num_steps - 1, idx))
        buckets.setdefault(idx, []).append(float(val))

    timestamps: list[datetime] = []
    values: list[float] = []
    missing_filled = 0
    last_val = ordered[0][1]

    for idx in range(num_steps):
        timestamps.append(start_ts + timedelta(seconds=idx * step_seconds))
        if idx in buckets:
            mean_val = float(sum(buckets[idx]) / len(buckets[idx]))
            last_val = mean_val
            values.append(round(mean_val, 4))
        else:
            # Causal carry-forward only (never uses future observations).
            missing_filled += 1
            values.append(round(last_val, 4))

    return PreparedSeries(
        request_class=request_class,
        timestamps=timestamps,
        values=np.asarray(values, dtype=np.float64),
        step_seconds=step_seconds,
        missing_points_filled=missing_filled,
        data_source=data_source,
        data_provenance=data_provenance,
    )


def generate_synthetic_trace(
    request_class: str,
    scenario: str = "steady",
    num_points: int = 180,
    step_seconds: int = 30,
    seed: int = 42,
) -> PreparedSeries:
    """Generate reproducible synthetic arrival-rate traces clearly labeled SYNTHETIC."""
    class_offset = REQUEST_CLASSES.index(request_class) if request_class in REQUEST_CLASSES else 0
    rng = np.random.default_rng(seed + class_offset * 101)
    base = _SYNTHETIC_BASE_RPS.get(request_class, 5.0)
    t = np.arange(num_points, dtype=np.float64)

    seasonal = 0.18 * base * np.sin(2.0 * math.pi * t / 24.0)
    noise = rng.normal(0.0, 0.06 * base, size=num_points)

    if scenario == "flash_sale":
        spike_center = int(num_points * 0.72)
        spike_width = max(4.0, num_points * 0.06)
        multiplier = 2.8 if request_class in ("checkout", "cart", "browse") else 1.5
        spike = base * multiplier * np.exp(-0.5 * ((t - spike_center) / spike_width) ** 2)
        series = base + seasonal + spike + noise
    elif scenario == "gradual_drift":
        drift = np.linspace(0.0, 1.15 * base, num_points)
        series = base + drift + seasonal + noise
    elif scenario == "high_checkout":
        mult = 2.4 if request_class == "checkout" else (1.5 if request_class == "cart" else 0.9)
        wave = base * mult * 0.45 * (1.0 + np.sin(2.0 * math.pi * t / 36.0 - 0.8))
        series = base + wave + seasonal * 0.5 + noise
    else:  # steady
        series = base + seasonal + noise

    series = np.clip(series, 0.1, None)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start_ts = now - timedelta(seconds=(num_points - 1) * step_seconds)
    timestamps = [start_ts + timedelta(seconds=i * step_seconds) for i in range(num_points)]

    return PreparedSeries(
        request_class=request_class,
        timestamps=timestamps,
        values=np.round(series, 4),
        step_seconds=step_seconds,
        missing_points_filled=0,
        data_source=f"synthetic:{scenario}",
        data_provenance=DataProvenance.SYNTHETIC,
    )


def split_series_chronological(
    series: PreparedSeries,
    train_ratio: float = 0.6,
    val_ratio: float = 0.2,
) -> ChronologicalSplit:
    """Split a time series chronologically without shuffling or leakage."""
    n = len(series.values)
    if n < 12:
        raise ValueError(f"Need at least 12 observations to split chronologically (got {n})")

    train_end = max(6, int(n * train_ratio))
    val_end = max(train_end + 3, int(n * (train_ratio + val_ratio)))
    if val_end >= n - 2:
        val_end = n - 3
        train_end = min(train_end, val_end - 2)

    return ChronologicalSplit(
        train_ts=series.timestamps[:train_end],
        train_y=series.values[:train_end],
        val_ts=series.timestamps[train_end:val_end],
        val_y=series.values[train_end:val_end],
        test_ts=series.timestamps[val_end:],
        test_y=series.values[val_end:],
    )
