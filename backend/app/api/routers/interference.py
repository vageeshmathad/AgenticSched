"""Interference Measurement Engine API endpoints (Phase 5)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.interference.resource_model import (
    compute_sensitivities_from_matrix,
    evaluate_resource_aware_model,
)
from app.interference.service import (
    add_perf_resource_sample,
    get_experiment_detail,
    get_interference_overview,
    get_matrix,
    get_pair_history,
    get_perf_resource_curves,
    halt_profiling_experiment,
    launch_profiling_experiment,
    list_ewma_history,
    list_experiments,
    record_ewma_observation,
)
from app.schemas.common import DataProvenance, ModuleStatusResponse
from app.schemas.interference import (
    EwmaHistoryOut,
    EwmaUpdateRequest,
    InterferenceExperimentOut,
    InterferenceExperimentStartRequest,
    InterferenceMatrixResponse,
    InterferenceOverviewResponse,
    PairMeasurementOut,
    PerfResourceFitOut,
    PerfResourceSampleIn,
    PerfResourceSampleOut,
    ResourceAwareModelResponse,
    ResourceSensitivityOut,
)

router = APIRouter(prefix="/interference", tags=["Interference"])
DbSession = Annotated[Session, Depends(get_db)]
WindowQ = Annotated[str, Query()]


@router.get("/status", response_model=ModuleStatusResponse)
def get_interference_status() -> ModuleStatusResponse:
    return ModuleStatusResponse(
        module="interference",
        title="Interference Measurement Engine",
        target_phase=5,
        status="active",
        data_provenance=DataProvenance.ACTUAL,
        message=(
            "Controlled profiling, asymmetric matrix, EWMA updates, "
            "and resource-aware models active."
        ),
        planned_capabilities=[
            "Isolated vs co-located slowdown s_ab = (T_ab - T_a) / T_a",
            "Online EWMA updates with stability validation",
            "Resource-aware interference I_i and performance-resource curve fitting",
        ],
        items=[],
    )


@router.get("/overview", response_model=InterferenceOverviewResponse)
def read_interference_overview(
    db: DbSession,
    window: WindowQ = "5m",
) -> InterferenceOverviewResponse:
    return get_interference_overview(db, window=window)


@router.post("/experiments/start", response_model=InterferenceExperimentOut)
def start_interference_experiment(
    payload: InterferenceExperimentStartRequest,
    db: DbSession,
) -> InterferenceExperimentOut:
    return launch_profiling_experiment(db, payload, run_sync=False)


@router.post("/experiments/{exp_id}/stop", response_model=InterferenceExperimentOut)
def stop_interference_experiment(
    exp_id: str,
    db: DbSession,
) -> InterferenceExperimentOut:
    return halt_profiling_experiment(db, exp_id)


@router.get("/experiments", response_model=list[InterferenceExperimentOut])
def read_experiments(db: DbSession) -> list[InterferenceExperimentOut]:
    return list_experiments(db)


@router.get("/experiments/{exp_id}", response_model=InterferenceExperimentOut)
def read_experiment(exp_id: str, db: DbSession) -> InterferenceExperimentOut:
    return get_experiment_detail(db, exp_id)


@router.get("/matrix", response_model=InterferenceMatrixResponse)
def read_interference_matrix(db: DbSession) -> InterferenceMatrixResponse:
    return get_matrix(db)


@router.get("/pairs/{target_service}/{interferer}", response_model=list[PairMeasurementOut])
def read_pair_measurements(
    target_service: str,
    interferer: str,
    db: DbSession,
) -> list[PairMeasurementOut]:
    return get_pair_history(db, target_service, interferer)


@router.post("/ewma/update", response_model=EwmaHistoryOut)
def trigger_ewma_update(payload: EwmaUpdateRequest, db: DbSession) -> EwmaHistoryOut:
    return record_ewma_observation(db, payload)


@router.get("/ewma/history", response_model=list[EwmaHistoryOut])
def read_ewma_history(db: DbSession) -> list[EwmaHistoryOut]:
    return list_ewma_history(db)


@router.get("/sensitivities", response_model=list[ResourceSensitivityOut])
def read_resource_sensitivities(db: DbSession) -> list[ResourceSensitivityOut]:
    return compute_sensitivities_from_matrix(db)


@router.get("/resource-model", response_model=ResourceAwareModelResponse)
def read_resource_model(
    db: DbSession,
    window: WindowQ = "5m",
) -> ResourceAwareModelResponse:
    return evaluate_resource_aware_model(db, window=window)


@router.get("/validation", response_model=ResourceAwareModelResponse)
def read_validation_report(
    db: DbSession,
    window: WindowQ = "5m",
) -> ResourceAwareModelResponse:
    return evaluate_resource_aware_model(db, window=window)


@router.post("/perf-resource/sample", response_model=PerfResourceSampleOut)
def create_perf_resource_sample(
    payload: PerfResourceSampleIn,
    db: DbSession,
) -> PerfResourceSampleOut:
    return add_perf_resource_sample(db, payload)


@router.get("/perf-resource/{service}", response_model=PerfResourceFitOut)
def read_perf_resource_curve(
    service: str,
    db: DbSession,
    target_rps: Annotated[float, Query(gt=0.0)] = 15.0,
    target_sla_ms: Annotated[float, Query(gt=0.0)] = 250.0,
) -> PerfResourceFitOut:
    return get_perf_resource_curves(db, service, target_rps=target_rps, target_sla_ms=target_sla_ms)
