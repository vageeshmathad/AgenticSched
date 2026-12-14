"""Facade service for Phase 5 Interference Measurement Engine."""

import json

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.interference.ewma import apply_ewma_update
from app.interference.perf_resource import fit_service_perf_resource
from app.interference.profiler import start_experiment, stop_experiment
from app.interference.resource_model import evaluate_resource_aware_model
from app.models.interference import (
    InterferenceEwmaHistoryRecord,
    InterferenceExperimentRecord,
    InterferenceMatrixCellRecord,
    InterferencePairMeasurementRecord,
    PerformanceResourceSampleRecord,
)
from app.schemas.common import DataProvenance
from app.schemas.interference import (
    EwmaHistoryOut,
    EwmaUpdateRequest,
    InterferenceExperimentOut,
    InterferenceExperimentStartRequest,
    InterferenceMatrixResponse,
    InterferenceOverviewResponse,
    MatrixCellOut,
    PairMeasurementOut,
    PerfResourceFitOut,
    PerfResourceSampleIn,
    PerfResourceSampleOut,
)

DEFAULT_TARGETS = ["checkout", "cart", "browse", "login"]
DEFAULT_INTERFERERS = [
    "cpu_intensive",
    "memory_intensive",
    "io_intensive",
    "network_intensive",
    "checkout",
    "browse",
]

INTERFERENCE_LIMITATIONS: list[str] = [
    "Unmeasured pairs remain marked Unavailable rather than extrapolated to zero.",
    "Asymmetric slowdown s_ab = (T_ab - T_a) / T_a captures directed contention.",
    (
        "Resource-aware I_i estimates sensitivities sigma_i^k from empirical matrix runs "
        "or priors when unmeasured."
    ),
    (
        "Performance-resource curves flag unsuitable fits (R^2 < 0.50 or < 3 CPU points) "
        "instead of forcing sizing."
    ),
]


def _exp_to_schema(rec: InterferenceExperimentRecord) -> InterferenceExperimentOut:
    return InterferenceExperimentOut(
        id=rec.id,
        name=rec.name,
        status=rec.status,  # type: ignore[arg-type]
        target_node=rec.target_node,
        targets=json.loads(rec.targets_json),
        interferers=json.loads(rec.interferers_json),
        repetitions=rec.repetitions,
        concurrency=rec.concurrency,
        measure_sec=rec.measure_sec,
        intensity=rec.intensity,
        pairs_completed=rec.pairs_completed,
        pairs_total=rec.pairs_total,
        error_message=rec.error_message,
        started_at=rec.started_at,
        ended_at=rec.ended_at,
    )


def _pair_to_schema(rec: InterferencePairMeasurementRecord) -> PairMeasurementOut:
    return PairMeasurementOut(
        id=rec.id,
        experiment_id=rec.experiment_id,
        target_service=rec.target_service,
        interferer=rec.interferer,
        node_name=rec.node_name,
        sample_count=rec.sample_count,
        t_a_mean_ms=rec.t_a_mean_ms,
        t_a_median_ms=rec.t_a_median_ms,
        t_a_p95_ms=rec.t_a_p95_ms,
        t_a_std_ms=rec.t_a_std_ms,
        throughput_a_rps=rec.throughput_a_rps,
        t_ab_mean_ms=rec.t_ab_mean_ms,
        t_ab_median_ms=rec.t_ab_median_ms,
        t_ab_p95_ms=rec.t_ab_p95_ms,
        t_ab_std_ms=rec.t_ab_std_ms,
        throughput_ab_rps=rec.throughput_ab_rps,
        s_ab=rec.s_ab,
        s_ba=rec.s_ba,
        cpu_a_cores=rec.cpu_a_cores,
        cpu_ab_cores=rec.cpu_ab_cores,
        mem_a_mb=rec.mem_a_mb,
        mem_ab_mb=rec.mem_ab_mb,
        throttled_ratio_ab=rec.throttled_ratio_ab,
        failure_rate_a=rec.failure_rate_a,
        failure_rate_ab=rec.failure_rate_ab,
        background_cpu_delta=rec.background_cpu_delta,
        recorded_at=rec.recorded_at,
    )


def get_matrix(db: Session) -> InterferenceMatrixResponse:
    records = db.scalars(select(InterferenceMatrixCellRecord)).all()
    cell_map = {(r.target_service, r.interferer): r for r in records}

    rows = sorted(set(DEFAULT_TARGETS) | {r.target_service for r in records})
    cols = sorted(set(DEFAULT_INTERFERERS) | {r.interferer for r in records})

    cells: list[MatrixCellOut] = []
    any_measured = False
    for r_name in rows:
        for c_name in cols:
            rec = cell_map.get((r_name, c_name))
            if rec is None:
                cells.append(
                    MatrixCellOut(
                        target_service=r_name,
                        interferer=c_name,
                        sample_count=0,
                        confidence="none",
                        provenance=DataProvenance.UNAVAILABLE,
                    )
                )
            else:
                any_measured = True
                eff = rec.online_s_ab if rec.online_s_ab is not None else rec.offline_s_ab
                cells.append(
                    MatrixCellOut(
                        target_service=r_name,
                        interferer=c_name,
                        offline_s_ab=rec.offline_s_ab,
                        online_s_ab=rec.online_s_ab,
                        effective_s_ab=eff,
                        sample_count=rec.sample_count,
                        std_dev=rec.std_dev,
                        confidence=rec.confidence,  # type: ignore[arg-type]
                        provenance=DataProvenance.ACTUAL,
                        updated_at=rec.updated_at,
                    )
                )

    return InterferenceMatrixResponse(
        rows=rows,
        cols=cols,
        cells=cells,
        provenance=DataProvenance.ACTUAL if any_measured else DataProvenance.UNAVAILABLE,
    )


def launch_profiling_experiment(
    db: Session,
    req: InterferenceExperimentStartRequest,
    *,
    run_sync: bool = False,
) -> InterferenceExperimentOut:
    rec = start_experiment(db, req, run_sync=run_sync)
    return _exp_to_schema(rec)


def halt_profiling_experiment(db: Session, exp_id: str) -> InterferenceExperimentOut:
    rec = stop_experiment(db, exp_id)
    if rec is None:
        raise NotFoundError(f"Interference experiment '{exp_id}' not found.")
    return _exp_to_schema(rec)


def list_experiments(db: Session, limit: int = 20) -> list[InterferenceExperimentOut]:
    rows = db.scalars(
        select(InterferenceExperimentRecord)
        .order_by(desc(InterferenceExperimentRecord.started_at))
        .limit(limit)
    ).all()
    return [_exp_to_schema(r) for r in rows]


def get_experiment_detail(db: Session, exp_id: str) -> InterferenceExperimentOut:
    rec = db.get(InterferenceExperimentRecord, exp_id)
    if rec is None:
        raise NotFoundError(f"Interference experiment '{exp_id}' not found.")
    return _exp_to_schema(rec)


def get_pair_history(
    db: Session,
    target_service: str,
    interferer: str,
    limit: int = 30,
) -> list[PairMeasurementOut]:
    rows = db.scalars(
        select(InterferencePairMeasurementRecord)
        .where(
            InterferencePairMeasurementRecord.target_service == target_service,
            InterferencePairMeasurementRecord.interferer == interferer,
        )
        .order_by(desc(InterferencePairMeasurementRecord.recorded_at))
        .limit(limit)
    ).all()
    return [_pair_to_schema(r) for r in rows]


def list_recent_measurements(db: Session, limit: int = 40) -> list[PairMeasurementOut]:
    rows = db.scalars(
        select(InterferencePairMeasurementRecord)
        .order_by(desc(InterferencePairMeasurementRecord.recorded_at))
        .limit(limit)
    ).all()
    return [_pair_to_schema(r) for r in rows]


def list_ewma_history(db: Session, limit: int = 50) -> list[EwmaHistoryOut]:
    rows = db.scalars(
        select(InterferenceEwmaHistoryRecord)
        .order_by(desc(InterferenceEwmaHistoryRecord.recorded_at))
        .limit(limit)
    ).all()
    return [
        EwmaHistoryOut(
            id=r.id,
            target_service=r.target_service,
            interferer=r.interferer,
            previous_estimate=r.previous_estimate,
            observed_s_ab=r.observed_s_ab,
            new_estimate=r.new_estimate,
            lambda_val=r.lambda_val,
            accepted=r.accepted,
            rejection_reason=r.rejection_reason,
            recorded_at=r.recorded_at,
        )
        for r in rows
    ]


def record_ewma_observation(db: Session, req: EwmaUpdateRequest) -> EwmaHistoryOut:
    return apply_ewma_update(db, req)


def add_perf_resource_sample(db: Session, payload: PerfResourceSampleIn) -> PerfResourceSampleOut:
    rec = PerformanceResourceSampleRecord(
        service=payload.service,
        cpu_cores=payload.cpu_cores,
        request_rate_rps=payload.request_rate_rps,
        throughput_rps=payload.throughput_rps,
        mean_latency_ms=payload.mean_latency_ms,
        p95_latency_ms=payload.p95_latency_ms,
        error_rate=payload.error_rate,
        source="measured",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return PerfResourceSampleOut(
        id=rec.id,
        service=rec.service,
        cpu_cores=rec.cpu_cores,
        request_rate_rps=rec.request_rate_rps,
        throughput_rps=rec.throughput_rps,
        mean_latency_ms=rec.mean_latency_ms,
        p95_latency_ms=rec.p95_latency_ms,
        error_rate=rec.error_rate,
        source=rec.source,
        recorded_at=rec.recorded_at,
    )


def get_perf_resource_curves(
    db: Session,
    service: str,
    target_rps: float = 15.0,
    target_sla_ms: float = 250.0,
) -> PerfResourceFitOut:
    return fit_service_perf_resource(
        db,
        service,
        target_rps=target_rps,
        target_sla_ms=target_sla_ms,
    )


def get_interference_overview(db: Session, window: str = "5m") -> InterferenceOverviewResponse:
    matrix = get_matrix(db)
    experiments = list_experiments(db, limit=15)
    measurements = list_recent_measurements(db, limit=30)
    ewma_hist = list_ewma_history(db, limit=40)
    res_model = evaluate_resource_aware_model(db, window=window)
    fits = [fit_service_perf_resource(db, svc) for svc in DEFAULT_TARGETS]

    return InterferenceOverviewResponse(
        provenance=matrix.provenance,
        matrix=matrix,
        experiments=experiments,
        recent_measurements=measurements,
        ewma_history=ewma_hist,
        resource_model=res_model,
        perf_resource_fits=fits,
        limitations=INTERFERENCE_LIMITATIONS,
    )
