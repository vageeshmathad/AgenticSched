"""Pydantic contracts for Phase 3 Workload Management."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

ScenarioLiteral = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]

BackgroundJobLiteral = Literal[
    "cpu_intensive",
    "memory_intensive",
    "io_intensive",
    "network_intensive",
]


class WorkloadScenarioInfo(BaseModel):
    """Describes an available traffic scenario."""

    name: ScenarioLiteral
    title: str
    description: str
    task_weights: dict[str, int]
    default_background_jobs: list[BackgroundJobLiteral]


class WorkloadStartRequest(BaseModel):
    """Validated request to start a Locust workload run."""

    scenario: ScenarioLiteral = "steady"
    concurrent_users: int = Field(default=8, ge=1, le=50)
    spawn_rate: int = Field(default=4, ge=1, le=20)
    duration_sec: int = Field(default=20, ge=5, le=600)
    seed: int = Field(default=42, ge=0, le=999999999)
    background_jobs: list[BackgroundJobLiteral] = Field(default_factory=list)
    background_intensity: int = Field(default=1, ge=1, le=5)
    target_url: str = "http://127.0.0.1:18080"


class WorkloadClassMetric(BaseModel):
    """Measured Locust stats for one request class."""

    requests: int
    failures: int
    avg_latency_ms: float
    p95_latency_ms: float
    rps: float


class WorkloadRunOut(BaseModel):
    """Serialized workload execution state and metrics."""

    id: str
    scenario: ScenarioLiteral
    status: Literal["running", "completed", "stopped", "failed"]
    target_url: str
    concurrent_users: int
    spawn_rate: int
    duration_sec: int
    seed: int
    background_jobs: list[BackgroundJobLiteral]
    background_intensity: int
    active_users: int
    request_count: int
    error_count: int
    failure_rate: float
    throughput_rps: float
    avg_latency_ms: float
    p95_latency_ms: float
    per_class: dict[str, WorkloadClassMetric]
    error_message: str | None
    started_at: datetime
    ended_at: datetime | None
    provenance: DataProvenance = DataProvenance.SYNTHETIC


class WorkloadLimits(BaseModel):
    """Safety caps enforced on workload generation."""

    max_concurrent_users: int
    max_spawn_rate: int
    max_duration_sec: int


class WorkloadOverviewResponse(BaseModel):
    """Full Workload Management dashboard payload."""

    active_run: WorkloadRunOut | None
    history: list[WorkloadRunOut]
    scenarios: list[WorkloadScenarioInfo]
    limits: WorkloadLimits
    provenance: DataProvenance = DataProvenance.SYNTHETIC
