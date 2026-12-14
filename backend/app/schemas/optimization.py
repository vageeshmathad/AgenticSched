"""Typed Pydantic contracts for Phase 7 Mathematical Optimization Engine."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance, OptimizerWeights

OptAlgorithmLiteral = Literal["nsga2", "milp", "greedy", "compare_all"]
OptSourceLiteral = Literal["auto", "actual_cluster", "synthetic_experiment"]
OptScenarioLiteral = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]


class NodeCapacityInput(BaseModel):
    """Kubernetes worker or test node capacity specification."""

    name: str
    role: str = "worker"
    ready: bool = True
    schedulable: bool = True
    cpu_capacity_cores: float = Field(gt=0.0)
    memory_capacity_mb: float = Field(gt=0.0)
    current_cpu_used_cores: float = Field(default=0.0, ge=0.0)
    current_memory_used_mb: float = Field(default=0.0, ge=0.0)
    provenance: DataProvenance = DataProvenance.ACTUAL


class ServiceProfileInput(BaseModel):
    """Microservice demand, resource footprint, replica bounds, and baseline timing."""

    service: str
    criticality: Literal["critical", "high", "normal", "deferrable"] = "normal"
    cpu_request_cores: float = Field(gt=0.0)
    memory_request_mb: float = Field(gt=0.0)
    cpu_per_rps_cores: float = Field(default=0.002, ge=0.0)
    replica_capacity_rps: float = Field(gt=0.0)
    base_latency_ms: float = Field(gt=0.0)
    min_replicas: int = Field(default=1, ge=1, le=20)
    max_replicas: int = Field(default=6, ge=1, le=20)
    perf_resource_suitable: bool = False
    cpu_sensitivity: float = 0.5
    memory_sensitivity: float = 0.35


class OptimizationRunRequest(BaseModel):
    """User configuration to trigger a reproducible optimization run."""

    scenario: OptScenarioLiteral = "flash_sale"
    source: OptSourceLiteral = "auto"
    algorithm: OptAlgorithmLiteral = "compare_all"
    population_size: int = Field(default=40, ge=12, le=200)
    generations: int = Field(default=30, ge=5, le=150)
    seed: int = Field(default=42, ge=0, le=999999)
    repeat_seeds: int = Field(default=1, ge=1, le=5)
    headroom_fraction: float = Field(default=0.10, ge=0.0, le=0.45)
    migration_budget: int | None = Field(default=None, ge=0, le=100)
    weights: OptimizerWeights | None = None
    demand_override_rps: dict[str, float] | None = None
    synthetic_node_scale: float = Field(default=1.0, ge=0.1, le=4.0)


class ObjectiveValuesOut(BaseModel):
    """Five distinct mathematical objective values (never hidden in one scalar)."""

    j_sla: float
    j_intf: float
    j_bal: float
    j_cost: float
    j_mig: float


class NodeAllocationOut(BaseModel):
    """Per-node placement, resource load, and remaining capacity after optimization."""

    node: str
    ready: bool
    schedulable: bool
    cpu_capacity_cores: float
    memory_capacity_mb: float
    cpu_allocated_cores: float
    memory_allocated_mb: float
    cpu_utilization_pct: float
    memory_utilization_pct: float
    remaining_cpu_cores: float
    remaining_memory_mb: float
    services: dict[str, int] = Field(default_factory=dict)


class ServiceAllocationOut(BaseModel):
    """Per-service replica distribution and delta vs current placement."""

    service: str
    current_replicas: int
    recommended_replicas: int
    replica_delta: int
    predicted_rps: float
    node_distribution: dict[str, int] = Field(default_factory=dict)
    utilization_ratio: float
    predicted_latency_ms: float


class OptimizationSolutionOut(BaseModel):
    """Complete evaluated scheduling placement solution."""

    solution_key: str
    source_algorithm: str
    is_selected: bool = False
    is_pareto: bool = False
    feasible: bool
    constraint_violations: list[str] = Field(default_factory=list)
    objectives: ObjectiveValuesOut
    weighted_compromise_score: float | None = None
    checkout_latency_ms: float
    sla_violation_rate: float
    chain_latencies_ms: dict[str, float] = Field(default_factory=dict)
    total_replicas: int
    total_migrations: int
    interference_coverage_pct: float
    unmeasured_pairs_count: int
    node_allocations: list[NodeAllocationOut] = Field(default_factory=list)
    service_allocations: list[ServiceAllocationOut] = Field(default_factory=list)
    selection_rationale: str | None = None


class BaselineComparisonItem(BaseModel):
    """Comparable evaluation summary for one scheduling method."""

    algorithm: str
    feasible_rate: float
    runs_count: int
    runtime_ms_mean: float
    runtime_ms_std: float = 0.0
    j_sla_mean: float
    j_sla_std: float = 0.0
    j_intf_mean: float
    j_bal_mean: float
    j_cost_mean: float
    j_mig_mean: float
    checkout_latency_ms_mean: float
    sla_violation_rate_mean: float
    total_replicas_mean: float
    total_migrations_mean: float
    notes: str | None = None


class OptimizationReadinessOut(BaseModel):
    """Live inspection of available inputs and solver compatibility."""

    ready: bool
    kubernetes_reachable: bool
    prometheus_reachable: bool
    worker_nodes_available: int
    services_count: int
    interference_measured_cells: int
    interference_total_cells: int
    forecast_classes_ready: int
    perf_resource_suitable_count: int
    pymoo_available: bool
    scipy_milp_available: bool
    ortools_available: bool
    ortools_note: str
    data_provenance: DataProvenance
    warnings: list[str] = Field(default_factory=list)


class OptimizationRunDetailOut(BaseModel):
    """Full persisted optimization run with Pareto front, recommendation, and baselines."""

    id: str
    scenario: str
    algorithm: str
    data_source: str
    data_provenance: DataProvenance
    status: str
    feasible: bool
    seed: int
    population_size: int
    generations: int
    runtime_ms: float
    pareto_count: int
    weights_used: OptimizerWeights
    headroom_fraction: float
    migration_budget: int | None = None
    demand_rps: dict[str, float] = Field(default_factory=dict)
    selected_recommendation: OptimizationSolutionOut | None = None
    pareto_solutions: list[OptimizationSolutionOut] = Field(default_factory=list)
    baseline_comparisons: list[BaselineComparisonItem] = Field(default_factory=list)
    infeasibility_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    proposal_only: bool = True
    created_at: datetime


class OptimizationOverviewOut(BaseModel):
    """Top-level Optimization Engine workspace payload."""

    readiness: OptimizationReadinessOut
    latest_run: OptimizationRunDetailOut | None = None
    history: list[OptimizationRunDetailOut] = Field(default_factory=list)
    nodes_preview: list[NodeCapacityInput] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
