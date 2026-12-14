"""Pydantic contracts for Phase 5 Interference Measurement Engine."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

ConfidenceLevel = Literal["high", "medium", "low", "none"]


class InterferenceExperimentStartRequest(BaseModel):
    """Configuration for a controlled profiling experiment."""

    name: str = Field(default="Controlled Interference Sweep", min_length=3, max_length=120)
    target_node: str = Field(default="agenticsched-worker", min_length=1)
    targets: list[str] = Field(default_factory=lambda: ["checkout", "browse", "cart"])
    interferers: list[str] = Field(
        default_factory=lambda: [
            "cpu_intensive",
            "memory_intensive",
            "io_intensive",
            "network_intensive",
        ]
    )
    repetitions: int = Field(default=2, ge=1, le=5)
    concurrency: int = Field(default=4, ge=1, le=12)
    measure_sec: int = Field(default=3, ge=2, le=20)
    warmup_sec: int = Field(default=1, ge=0, le=5)
    cooldown_sec: int = Field(default=1, ge=0, le=5)
    intensity: int = Field(default=2, ge=1, le=5)
    lambda_ewma: float = Field(default=0.3, gt=0.0, le=1.0)
    seed: int = Field(default=42, ge=0)


class InterferenceExperimentOut(BaseModel):
    id: str
    name: str
    status: Literal["running", "completed", "stopped", "failed"]
    target_node: str
    targets: list[str]
    interferers: list[str]
    repetitions: int
    concurrency: int
    measure_sec: int
    intensity: int
    pairs_completed: int
    pairs_total: int
    error_message: str | None = None
    started_at: datetime
    ended_at: datetime | None = None


class PairMeasurementOut(BaseModel):
    id: int
    experiment_id: str
    target_service: str
    interferer: str
    node_name: str
    sample_count: int
    t_a_mean_ms: float
    t_a_median_ms: float
    t_a_p95_ms: float
    t_a_std_ms: float
    throughput_a_rps: float
    t_ab_mean_ms: float
    t_ab_median_ms: float
    t_ab_p95_ms: float
    t_ab_std_ms: float
    throughput_ab_rps: float
    s_ab: float
    s_ba: float | None = None
    cpu_a_cores: float | None = None
    cpu_ab_cores: float | None = None
    mem_a_mb: float | None = None
    mem_ab_mb: float | None = None
    throttled_ratio_ab: float | None = None
    failure_rate_a: float
    failure_rate_ab: float
    background_cpu_delta: float | None = None
    recorded_at: datetime


class MatrixCellOut(BaseModel):
    target_service: str
    interferer: str
    offline_s_ab: float | None = None
    online_s_ab: float | None = None
    effective_s_ab: float | None = None
    sample_count: int
    std_dev: float | None = None
    confidence: ConfidenceLevel
    provenance: DataProvenance
    updated_at: datetime | None = None


class InterferenceMatrixResponse(BaseModel):
    rows: list[str]
    cols: list[str]
    cells: list[MatrixCellOut]
    provenance: DataProvenance


class EwmaUpdateRequest(BaseModel):
    target_service: str
    interferer: str
    observed_s_ab: float
    lambda_val: float = Field(default=0.3, gt=0.0, le=1.0)
    sample_count: int = Field(default=1, ge=1)
    failure_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    unstable_cluster: bool = False


class EwmaHistoryOut(BaseModel):
    id: int
    target_service: str
    interferer: str
    previous_estimate: float | None = None
    observed_s_ab: float
    new_estimate: float | None = None
    lambda_val: float
    accepted: bool
    rejection_reason: str | None = None
    recorded_at: datetime


class ResourceSensitivityOut(BaseModel):
    service: str
    cpu_sensitivity: float
    memory_sensitivity: float
    io_sensitivity: float
    network_sensitivity: float
    provenance: DataProvenance = DataProvenance.SIMULATED


class NodeContentionOut(BaseModel):
    node: str
    services_placed: list[str]
    cpu_utilization_pct: float | None = None
    memory_utilization_pct: float | None = None
    predicted_interference_score: float
    provenance: DataProvenance


class ServiceInterferenceEstimateOut(BaseModel):
    service: str
    node: str | None = None
    predicted_i: float
    observed_s_ab: float | None = None
    absolute_error: float | None = None
    provenance: DataProvenance


class ResourceAwareModelResponse(BaseModel):
    sensitivities: list[ResourceSensitivityOut]
    node_contention: list[NodeContentionOut]
    service_estimates: list[ServiceInterferenceEstimateOut]
    mae: float | None = None
    rmse: float | None = None
    provenance: DataProvenance


class PerfResourceSampleIn(BaseModel):
    service: str
    cpu_cores: float = Field(gt=0.0, le=16.0)
    request_rate_rps: float = Field(ge=0.0)
    throughput_rps: float = Field(ge=0.0)
    mean_latency_ms: float = Field(gt=0.0)
    p95_latency_ms: float = Field(gt=0.0)
    error_rate: float = Field(default=0.0, ge=0.0, le=1.0)


class PerfResourceSampleOut(PerfResourceSampleIn):
    id: int
    source: str
    recorded_at: datetime


class PerfResourceFitOut(BaseModel):
    service: str
    sample_count: int
    samples: list[PerfResourceSampleOut]
    alpha_f: float | None = None
    beta_f: float | None = None
    throughput_r2: float | None = None
    throughput_rmse: float | None = None
    gamma_f: float | None = None
    delay_r2: float | None = None
    delay_rmse: float | None = None
    suitable: bool
    suitability_reason: str
    recommended_min_cpu_cores: float | None = None
    recommended_replicas: int | None = None
    target_rps_for_calc: float = 15.0
    target_sla_ms_for_calc: float = 250.0
    provenance: DataProvenance


class InterferenceOverviewResponse(BaseModel):
    provenance: DataProvenance
    matrix: InterferenceMatrixResponse
    experiments: list[InterferenceExperimentOut]
    recent_measurements: list[PairMeasurementOut]
    ewma_history: list[EwmaHistoryOut]
    resource_model: ResourceAwareModelResponse
    perf_resource_fits: list[PerfResourceFitOut]
    limitations: list[str]
