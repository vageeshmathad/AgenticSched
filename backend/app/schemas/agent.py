"""Typed Pydantic contracts for Phase 8 Agentic AI Supervisor."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

SituationTypeLiteral = Literal[
    "normal_operation",
    "increasing_workload",
    "flash_sale_spike",
    "checkout_pressure",
    "cpu_contention",
    "memory_pressure",
    "noisy_neighbour_interference",
    "service_degradation",
    "node_degradation",
    "forecasted_overload",
    "insufficient_evidence",
    "infeasible_optimization",
]

ConfidenceLevelLiteral = Literal[
    "high_evidence",
    "moderate_evidence",
    "low_evidence",
    "insufficient_evidence",
]

RecommendationStatusLiteral = Literal[
    "draft",
    "awaiting_review",
    "approved",
    "rejected",
    "expired",
    "superseded",
]

ScenarioLiteral = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]


class ObservationItemOut(BaseModel):
    category: str
    metric_key: str
    value: Any = None
    unit: str | None = None
    source: str
    provenance: DataProvenance
    freshness_sec: float | None = None
    available: bool
    observed_at: datetime


class WorkflowStepOut(BaseModel):
    step: str
    status: Literal["completed", "skipped", "failed"]
    detail: str


class SituationAssessmentOut(BaseModel):
    situation_type: SituationTypeLiteral
    severity: Literal["info", "warning", "critical"]
    confidence_level: ConfidenceLevelLiteral
    affected_services: list[str] = Field(default_factory=list)
    relevant_classes: list[str] = Field(default_factory=list)
    detected_risks: list[str] = Field(default_factory=list)
    evidence_reasons: list[str] = Field(default_factory=list)
    data_provenance: DataProvenance
    freshness_sec: float | None = None
    observations: list[ObservationItemOut] = Field(default_factory=list)


class ToolCallOut(BaseModel):
    step_order: int
    tool_name: str
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] = Field(default_factory=dict)
    status: Literal["ok", "error", "rejected"]
    duration_ms: float
    error_message: str | None = None
    called_at: datetime


class ValidationCheckOut(BaseModel):
    check_name: str
    passed: bool
    detail: str


class ReviewRecordOut(BaseModel):
    id: int
    recommendation_id: str
    action: Literal["approved", "rejected"]
    reviewer_id: str
    reviewer_role: str
    comment: str | None = None
    reviewed_at: datetime


class AgentRecommendationOut(BaseModel):
    id: str
    decision_id: str
    status: RecommendationStatusLiteral
    action_type: str
    optimization_run_id: str | None = None
    solution_key: str | None = None
    feasible: bool
    validation_passed: bool
    confidence_level: ConfidenceLevelLiteral
    checkout_latency_ms: float | None = None
    sla_violation_rate: float | None = None
    total_replicas: int | None = None
    total_migrations: int | None = None
    expected_delta: dict[str, Any] = Field(default_factory=dict)
    validation_results: list[ValidationCheckOut] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    rationale: str
    proposal_only: bool = True
    expires_at: datetime
    created_at: datetime
    reviews: list[ReviewRecordOut] = Field(default_factory=list)


class AgentDecisionRunRequest(BaseModel):
    scenario: ScenarioLiteral = "flash_sale"
    trigger: Literal["manual_operator", "scheduled_check", "workload_alert"] = "manual_operator"
    source: Literal["auto", "actual_cluster", "synthetic_experiment"] = "auto"
    idempotency_key: str | None = Field(default=None, max_length=64)
    seed: int = Field(default=42, ge=0, le=999999)
    untrusted_operator_note: str | None = Field(default=None, max_length=300)


class AgentReviewRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class AgentDecisionDetailOut(BaseModel):
    id: str
    idempotency_key: str | None = None
    trigger: str
    scenario: str
    decision_mode: Literal["deterministic_fallback", "llm_assisted", "human_override"]
    llm_provider: str
    llm_model: str | None = None
    status: str
    situation_type: SituationTypeLiteral
    severity: Literal["info", "warning", "critical"]
    confidence_level: ConfidenceLevelLiteral
    affected_services: list[str] = Field(default_factory=list)
    relevant_classes: list[str] = Field(default_factory=list)
    workflow_steps: list[WorkflowStepOut] = Field(default_factory=list)
    candidate_comparisons: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    summary: str
    explanation: str
    started_at: datetime
    completed_at: datetime | None = None
    observations: list[ObservationItemOut] = Field(default_factory=list)
    tool_calls: list[ToolCallOut] = Field(default_factory=list)
    recommendation: AgentRecommendationOut | None = None
    duplicate_reused: bool = False


class AgentPolicyOut(BaseModel):
    scenario: str
    cpu_high_pct: float
    mem_high_pct: float
    latency_sla_ratio: float
    intf_high_threshold: float
    max_migrations: int
    recommendation_ttl_sec: int
    protect_checkout: bool
    policy_summary: str
    updated_at: datetime


class AgentActivityItemOut(BaseModel):
    timestamp: datetime
    event_type: str
    decision_id: str
    status: str
    detail: str


class AgentStatusSummaryOut(BaseModel):
    status: Literal["active", "disabled"]
    agent_mode: Literal["disabled", "approval_required", "autonomous"]
    decision_mode: Literal["deterministic_fallback", "llm_assisted"]
    llm_provider: str
    llm_key_configured: bool
    llm_operational: bool
    fallback_active: bool
    autonomous_execution_enabled: bool = False
    latest_decision_id: str | None = None
    latest_situation: str | None = None
    pending_recommendations_count: int = 0
    latest_confidence: ConfidenceLevelLiteral | None = None
    message: str


class AgentOverviewOut(BaseModel):
    supervisor: AgentStatusSummaryOut
    current_assessment: SituationAssessmentOut
    latest_decision: AgentDecisionDetailOut | None = None
    recommendations: list[AgentRecommendationOut] = Field(default_factory=list)
    decision_history: list[AgentDecisionDetailOut] = Field(default_factory=list)
    policies: list[AgentPolicyOut] = Field(default_factory=list)
    activity_timeline: list[AgentActivityItemOut] = Field(default_factory=list)
