"""Performance-resource curve fitting, validation, and CPU/replica sizing."""

import math

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.interference import PerformanceResourceSampleRecord
from app.schemas.common import DataProvenance
from app.schemas.interference import PerfResourceFitOut, PerfResourceSampleOut


def _r2_and_rmse(y_true: np.ndarray, y_pred: np.ndarray) -> tuple[float, float]:
    residuals = y_true - y_pred
    rmse = float(np.sqrt(np.mean(residuals**2)))
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    if ss_tot <= 1e-12:
        r2 = 1.0 if ss_res <= 1e-12 else 0.0
    else:
        r2 = 1.0 - (ss_res / ss_tot)
    return round(r2, 4), round(rmse, 4)


def fit_service_perf_resource(
    db: Session,
    service: str,
    *,
    target_rps: float = 15.0,
    target_sla_ms: float = 250.0,
) -> PerfResourceFitOut:
    """Fit Throughput(f, phi)=alpha*(phi-beta) and Delay(f, phi)=phi^gamma with R^2 validation."""
    rows = db.scalars(
        select(PerformanceResourceSampleRecord)
        .where(PerformanceResourceSampleRecord.service == service)
        .order_by(PerformanceResourceSampleRecord.cpu_cores.asc())
    ).all()

    samples_out = [
        PerfResourceSampleOut(
            id=r.id,
            service=r.service,
            cpu_cores=r.cpu_cores,
            request_rate_rps=r.request_rate_rps,
            throughput_rps=r.throughput_rps,
            mean_latency_ms=r.mean_latency_ms,
            p95_latency_ms=r.p95_latency_ms,
            error_rate=r.error_rate,
            source=r.source,
            recorded_at=r.recorded_at,
        )
        for r in rows
    ]

    if len(rows) < 3 or len({round(r.cpu_cores, 4) for r in rows}) < 3:
        return PerfResourceFitOut(
            service=service,
            sample_count=len(rows),
            samples=samples_out,
            suitable=False,
            suitability_reason=(
                "Insufficient distinct CPU allocation operating points "
                f"({len(rows)} samples; >= 3 required to fit and validate models)."
            ),
            target_rps_for_calc=target_rps,
            target_sla_ms_for_calc=target_sla_ms,
            provenance=DataProvenance.ACTUAL if rows else DataProvenance.UNAVAILABLE,
        )

    phi = np.array([r.cpu_cores for r in rows], dtype=float)
    thr = np.array([r.throughput_rps for r in rows], dtype=float)
    delay_sec = np.array([max(1e-4, r.mean_latency_ms / 1000.0) for r in rows], dtype=float)

    # 1. Throughput(f, phi) = alpha_f * (phi - beta_f) = alpha_f * phi - alpha_f * beta_f
    slope, intercept = np.polyfit(phi, thr, 1)
    alpha_f = float(slope)
    beta_f = float(-intercept / slope) if abs(slope) > 1e-9 else 0.0
    thr_pred = alpha_f * (phi - beta_f)
    thr_r2, thr_rmse = _r2_and_rmse(thr, thr_pred)

    # 2. Delay(f, phi) = phi^gamma_f -> log(delay_sec) = gamma_f * log(phi)
    # Fit gamma_f cleanly via log-space least squares when phi != 1
    valid_phi = np.abs(np.log(np.clip(phi, 1e-4, None))) > 1e-6
    if np.any(valid_phi):
        log_phi = np.log(phi[valid_phi])
        log_d = np.log(delay_sec[valid_phi])
        gamma_f = float(np.dot(log_phi, log_d) / np.dot(log_phi, log_phi))
    else:
        gamma_f = 0.0
    delay_pred_ms = (phi**gamma_f) * 1000.0
    delay_r2, delay_rmse = _r2_and_rmse(delay_sec * 1000.0, delay_pred_ms)

    # Honest suitability assessment
    reasons: list[str] = []
    if alpha_f <= 0:
        reasons.append(f"non-positive throughput slope (alpha={alpha_f:.2f})")
    if thr_r2 < 0.50:
        reasons.append(f"low throughput R^2 ({thr_r2:.2f} < 0.50)")
    if gamma_f >= 0:
        reasons.append(f"delay does not decrease with CPU (gamma={gamma_f:.2f} >= 0)")
    if delay_r2 < 0.30:
        reasons.append(f"delay power-law R^2={delay_r2:.2f} < 0.30")

    suitable = alpha_f > 0 and thr_r2 >= 0.50
    if not reasons:
        suitability_reason = (
            f"Valid linear throughput fit (R^2={thr_r2:.2f}) and "
            f"latency power-law fit (R^2={delay_r2:.2f})."
        )
    elif suitable:
        suitability_reason = (
            f"Throughput model valid (R^2={thr_r2:.2f}); delay caveat: " + "; ".join(reasons)
        )
    else:
        suitability_reason = "Model unsuitable for sizing: " + "; ".join(reasons)

    rec_cpu: float | None = None
    rec_replicas: int | None = None
    if suitable and alpha_f > 0:
        # Minimum CPU to sustain target_rps: phi >= beta_f + target_rps / alpha_f
        cpu_for_thr = max(0.05, beta_f + (target_rps / alpha_f))
        cpu_for_sla = 0.05
        if gamma_f < 0 and delay_r2 >= 0.30:
            target_delay_sec = max(1e-3, target_sla_ms / 1000.0)
            cpu_for_sla = max(0.05, target_delay_sec ** (1.0 / gamma_f))
        rec_cpu = round(min(16.0, max(cpu_for_thr, cpu_for_sla)), 3)
        # Assuming 0.25 cores per pod replica baseline
        rec_replicas = max(1, math.ceil(rec_cpu / 0.25))

    return PerfResourceFitOut(
        service=service,
        sample_count=len(rows),
        samples=samples_out,
        alpha_f=round(alpha_f, 4),
        beta_f=round(beta_f, 4),
        throughput_r2=thr_r2,
        throughput_rmse=thr_rmse,
        gamma_f=round(gamma_f, 4),
        delay_r2=delay_r2,
        delay_rmse=delay_rmse,
        suitable=suitable,
        suitability_reason=suitability_reason,
        recommended_min_cpu_cores=rec_cpu,
        recommended_replicas=rec_replicas,
        target_rps_for_calc=target_rps,
        target_sla_ms_for_calc=target_sla_ms,
        provenance=DataProvenance.ACTUAL,
    )
