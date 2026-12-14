"""Typed Pydantic contracts for Phase 9 Request-Level Scheduling Engine."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

RequestClassLiteral = Literal["checkout", "cart", "login", "search", "browse", "background"]
SchedulingPolicyLiteral = Literal[
    "fifo",
    "strict_priority",
    "weighted_fair_queuing",
    "earliest_deadline_first",
    "adaptive_priority",
]
ScenarioLiteral = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]


class SchedulingPolicyConfigOut(BaseModel):
    active_policy: SchedulingPolicyLiteral = "adaptive_priority"
    max_queue_capacity: int = Field(default=64, ge=4, le=1000)
    overload_threshold_ratio: float = Field(default=0.75, ge=0.2, le=0.98)
    max_wait_ms: int = Field(default=1200, ge=50, le=30000)
    max_retries: int = Field(default=2, ge=0, le=5)
    starvation_threshold_ms: int = Field(default=900, ge=100, le=30000)
    aging_boost_per_sec: float = Field(default=25.0, ge=0.0, le=200.0)
    protect_checkout: bool = True
    background_defer_on_overload: bool = True
    wfq_weights: dict[str, int] = Field(
        default_factory=lambda: {
            "checkout": 10,
            "cart": 6,
            "login": 5,
            "search": 4,
            "browse": 4,
            "background": 1,
        }
    )


class RequestSubmitIn(BaseModel):
    """Controlled request submission; server ignores client-spoofed priority claims."""

    route_path: str = "/api/v1/checkout"
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=64)
    deadline_ms: int | None = Field(default=None, ge=1, le=60000)
    retry_count: int = Field(default=0, ge=0, le=10)
    claimed_priority: int | None = None
    claimed_class: str | None = None
    execution_mode: Literal["simulated_chain", "live_gateway"] = "simulated_chain"


class TraceSpanOut(BaseModel):
    stage: str
    service: str
    parallel_group: str | None = None
    duration_ms: float
    status: str


class SchedulingRequestOut(BaseModel):
    id: str
    idempotency_key: str | None = None
    route_path: str
    request_class: RequestClassLiteral
    chain_id: str
    policy_used: SchedulingPolicyLiteral
    priority: int
    spoofing_detected: bool = False
    queue_name: str
    retry_count: int
    estimated_cpu_cost: float
    status: str
    rejection_reason: str | None = None
    queue_wait_ms: float
    service_exec_ms: float
    end_to_end_ms: float
    target_sla_ms: int
    sla_met: bool
    provenance: DataProvenance
    trace: list[TraceSpanOut] = Field(default_factory=list)
    arrived_at: datetime
    deadline_at: datetime
    completed_at: datetime | None = None
    duplicate_reused: bool = False


class SchedulingDecisionOut(BaseModel):
    id: int
    request_id: str
    request_class: str
    policy: str
    decision: str
    score: float
    queue_depth_at_decision: int
    reason: str
    decided_at: datetime


class QueueOverviewOut(BaseModel):
    queue_backend: str
    redis_connected: bool
    total_depth: int
    max_capacity: int
    overload_active: bool
    per_class_depth: dict[str, int] = Field(default_factory=dict)
    queued_items: list[dict[str, Any]] = Field(default_factory=list)


class RequestClassMetricOut(BaseModel):
    request_class: str
    priority: int
    submitted: int
    completed: int
    rejected: int
    deferred: int
    expired: int
    throughput_rps: float
    mean_wait_ms: float
    mean_latency_ms: float
    p95_latency_ms: float
    failure_rate: float


class SchedulingExperimentRunIn(BaseModel):
    scenario: ScenarioLiteral = "flash_sale"
    policies: list[SchedulingPolicyLiteral] = Field(
        default_factory=lambda: [
            "fifo",
            "strict_priority",
            "weighted_fair_queuing",
            "earliest_deadline_first",
            "adaptive_priority",
        ],
        min_length=1,
    )
    request_count: int = Field(default=60, ge=10, le=300)
    concurrency: int = Field(default=8, ge=1, le=32)
    seed: int = Field(default=42, ge=0, le=999999)
    repeat_seeds: int = Field(default=1, ge=1, le=5)
    execution_mode: Literal["simulated_chain", "live_gateway"] = "simulated_chain"


class SchedulingMetricOut(BaseModel):
    experiment_id: str
    scenario: str
    policy: str
    mean_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    mean_queue_wait_ms: float
    throughput_rps: float
    failure_rate: float
    timeout_rate: float
    admission_rejection_rate: float
    checkout_success_rate: float
    checkout_sla_violation_rate: float
    priority_satisfaction: float
    background_completion_rate: float
    starvation_incidents: int
    jains_fairness_index: float
    scheduling_overhead_ms: float
    per_class: dict[str, dict[str, float]] = Field(default_factory=dict)
    std_summary: dict[str, float] = Field(default_factory=dict)


class SchedulingExperimentOut(BaseModel):
    id: str
    scenario: str
    policy: str
    seed: int
    repeat_seeds: int
    request_count: int
    concurrency: int
    provenance: DataProvenance
    status: str
    created_at: datetime
    metrics: list[SchedulingMetricOut] = Field(default_factory=list)


class SchedulingOverviewOut(BaseModel):
    status: str
    active_policy: SchedulingPolicyConfigOut
    queue: QueueOverviewOut
    provenance: DataProvenance
    total_requests_processed: int
    mean_queue_wait_ms: float
    p95_latency_ms: float
    admission_rejection_rate: float
    checkout_sla_compliance_rate: float
    per_class_metrics: list[RequestClassMetricOut] = Field(default_factory=list)
    recent_requests: list[SchedulingRequestOut] = Field(default_factory=list)
    recent_decisions: list[SchedulingDecisionOut] = Field(default_factory=list)
    experiments: list[SchedulingExperimentOut] = Field(default_factory=list)
    latest_comparison: list[SchedulingMetricOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
