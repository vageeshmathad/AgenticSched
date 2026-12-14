"""Typed Pydantic contracts for Phase 11 Adaptive Scheduling Orchestration."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataProvenance

ControlModeLiteral = Literal["observe_only", "recommendation_only", "human_approved_execution"]
TriggerTypeLiteral = Literal[
    "periodic",
    "workload",
    "threshold",
    "forecast",
    "execution_verification",
    "manual",
]
ScenarioLiteral = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]
StrategyLiteral = Literal[
    "default_k8s",
    "fixed_priority",
    "optimization_no_agent",
    "full_adaptive_orchestration",
]


class OrchestrationPolicyConfigOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    control_mode: ControlModeLiteral = "observe_only"
    periodic_interval_sec: int = Field(default=60, ge=10, le=3600)
    cooldown_sec: int = Field(default=30, ge=0, le=600)
    min_observation_sec: int = Field(default=10, ge=0, le=300)
    hysteresis_cpu_delta_pct: float = Field(default=8.0, ge=1.0, le=50.0)
    hysteresis_latency_delta_ms: float = Field(default=40.0, ge=5.0, le=500.0)
    min_improvement_ratio: float = Field(default=0.05, ge=0.0, le=0.5)
    max_actions_per_hour: int = Field(default=6, ge=1, le=60)
    rollback_cooldown_sec: int = Field(default=60, ge=0, le=600)
    max_concurrent_cycles: int = Field(default=1, ge=1, le=3)


class OrchestrationStageOut(BaseModel):
    stage_order: int
    stage_name: str
    status: Literal["completed", "skipped", "awaiting_approval", "failed", "interrupted"]
    evidence_ref: str | None = None
    detail: str
    timestamp: datetime


class OrchestrationCycleRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: ScenarioLiteral = "flash_sale"
    trigger_type: TriggerTypeLiteral = "manual"
    target_deployment: str = Field(default="recommendation", min_length=1, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=64)
    bypass_cooldown: bool = False


class OrchestrationCycleOut(BaseModel):
    id: str
    idempotency_key: str | None = None
    trigger_type: str
    scenario: str
    control_mode: ControlModeLiteral
    status: str
    current_stage: str
    stages: list[OrchestrationStageOut] = Field(default_factory=list)
    pre_metrics: dict[str, Any] = Field(default_factory=dict)
    post_metrics: dict[str, Any] = Field(default_factory=dict)
    outcome_comparison: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    workload_confounder_detected: bool = False
    decision_id: str | None = None
    recommendation_id: str | None = None
    execution_plan_id: str | None = None
    execution_run_id: str | None = None
    summary: str
    started_at: datetime
    last_heartbeat_at: datetime | None = None
    lease_expires_at: datetime | None = None
    completed_at: datetime | None = None


class OrchestrationExperimentRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: ScenarioLiteral = "flash_sale"
    strategies: list[StrategyLiteral] = Field(
        default_factory=lambda: [
            "default_k8s",
            "fixed_priority",
            "optimization_no_agent",
            "full_adaptive_orchestration",
        ],
        min_length=1,
    )
    request_count: int = Field(default=120, ge=20, le=300)
    concurrency: int = Field(default=16, ge=2, le=32)
    seed: int = Field(default=42, ge=0, le=999999)
    repeat_seeds: int = Field(default=3, ge=1, le=5)


class OrchestrationBenchmarkMetricOut(BaseModel):
    experiment_id: str
    scenario: str
    strategy: str
    sample_count: int
    checkout_success_mean: float
    checkout_success_std: float
    p95_latency_mean_ms: float
    p95_latency_std_ms: float
    p99_latency_mean_ms: float
    sla_violation_rate_mean: float
    throughput_rps_mean: float
    jains_fairness_mean: float
    starvation_incidents_mean: float
    resource_efficiency_score: float
    interference_score: float
    scaling_actions_count: float
    execution_overhead_ms: float
    stability_score: float
    rollback_count: float
    submitted_count_mean: float = 0.0
    completed_count_mean: float = 0.0
    dropped_count_mean: float = 0.0
    expired_count_mean: float = 0.0
    failed_count_mean: float = 0.0
    completion_rate_mean: float = 0.0
    oscillation_events_count: float = 0.0


class OrchestrationExperimentOut(BaseModel):
    id: str
    scenario: str
    seed: int
    repeat_seeds: int
    request_count: int
    concurrency: int
    provenance: DataProvenance
    status: str
    created_at: datetime
    metrics: list[OrchestrationBenchmarkMetricOut] = Field(default_factory=list)


class OrchestrationOverviewOut(BaseModel):
    status: str
    policy: OrchestrationPolicyConfigOut
    provenance: DataProvenance
    active_cycles: int
    completed_cycles: int
    interrupted_recovered: int
    latest_cycle: OrchestrationCycleOut | None = None
    cycles: list[OrchestrationCycleOut] = Field(default_factory=list)
    experiments: list[OrchestrationExperimentOut] = Field(default_factory=list)
    latest_comparison: list[OrchestrationBenchmarkMetricOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
