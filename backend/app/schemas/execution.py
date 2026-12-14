"""Typed Pydantic contracts for Phase 10 Controlled Kubernetes Execution Engine."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataProvenance

PlanStatusLiteral = Literal[
    "draft",
    "awaiting_approval",
    "approved",
    "rejected",
    "expired",
    "executing",
    "succeeded",
    "failed",
    "rolled_back",
    "cancelled",
]

DEFAULT_ALLOWED_DEPLOYMENTS: list[str] = [
    "gateway",
    "authentication",
    "user",
    "catalog",
    "search",
    "recommendation",
    "cart",
    "inventory",
    "pricing",
    "payment",
    "shipping",
    "order",
    "notification",
    "background-workers",
]

CHECKOUT_CRITICAL_DEPLOYMENTS: list[str] = [
    "gateway",
    "cart",
    "inventory",
    "pricing",
    "payment",
    "shipping",
    "order",
    "notification",
]


class ExecutionPolicyConfigOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_namespaces: list[str] = Field(default_factory=lambda: ["ecommerce"])
    allowed_deployments: list[str] = Field(
        default_factory=lambda: list(DEFAULT_ALLOWED_DEPLOYMENTS)
    )
    min_replicas: int = Field(default=1, ge=1, le=10)
    max_replicas: int = Field(default=5, ge=1, le=20)
    max_replica_increase_per_op: int = Field(default=2, ge=1, le=5)
    max_replica_decrease_per_op: int = Field(default=2, ge=1, le=5)
    protected_min_checkout_replicas: int = Field(default=1, ge=1, le=5)
    max_concurrent_executions: int = Field(default=1, ge=1, le=3)
    execution_timeout_sec: int = Field(default=30, ge=5, le=120)
    rollout_timeout_sec: int = Field(default=45, ge=5, le=180)
    cooldown_sec: int = Field(default=15, ge=0, le=600)
    headroom_fraction: float = Field(default=0.15, ge=0.05, le=0.5)
    rollback_latency_threshold_ms: float = Field(default=600.0, ge=100.0, le=5000.0)
    plan_ttl_sec: int = Field(default=600, ge=60, le=3600)


class ExecutionPlanCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_id: str = Field(min_length=3, max_length=32)
    target_namespace: str = Field(default="ecommerce", min_length=1, max_length=64)
    target_deployment: str = Field(min_length=1, max_length=64)
    proposed_replicas: int | None = Field(default=None, ge=1, le=20)
    operation: Literal["scale_deployment"] = "scale_deployment"


class ExecutionReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=500)


class ExecutionStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=64)


class RollbackProposeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class ExecutionValidationOut(BaseModel):
    check_name: str
    passed: bool
    detail: str
    checked_at: datetime


class ExecutionApprovalOut(BaseModel):
    id: int
    plan_id: str
    plan_hash_at_decision: str
    action: Literal["approved", "rejected"]
    actor_id: str
    actor_role: str
    comment: str | None = None
    decided_at: datetime


class ExecutionPlanOut(BaseModel):
    id: str
    source_recommendation_id: str
    source_optimization_run_id: str | None = None
    target_namespace: str
    target_deployment: str
    operation: str
    current_replicas: int
    proposed_replicas: int
    current_revision: str
    resource_version: str | None = None
    expected_resource_impact: dict[str, Any] = Field(default_factory=dict)
    reason: str
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    sla_implications: str
    risk_classification: str
    rollback_strategy: str
    plan_hash: str
    status: PlanStatusLiteral
    validation_passed: bool
    validations: list[ExecutionValidationOut] = Field(default_factory=list)
    approvals: list[ExecutionApprovalOut] = Field(default_factory=list)
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class ExecutionStepOut(BaseModel):
    step_order: int
    step_name: str
    status: str
    detail: str
    recorded_at: datetime


class ExecutionRunOut(BaseModel):
    id: str
    plan_id: str
    idempotency_key: str
    actor_id: str
    actor_role: str
    status: str
    pre_metrics: dict[str, Any] = Field(default_factory=dict)
    post_metrics: dict[str, Any] = Field(default_factory=dict)
    k8s_response: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    steps: list[ExecutionStepOut] = Field(default_factory=list)
    started_at: datetime
    completed_at: datetime | None = None


class ExecutionAuditOut(BaseModel):
    id: int
    plan_id: str | None = None
    run_id: str | None = None
    actor_id: str
    actor_role: str
    action: str
    target: str
    detail: str
    outcome: str
    created_at: datetime


class ExecutionRollbackOut(BaseModel):
    id: str
    plan_id: str
    run_id: str
    target_namespace: str
    target_deployment: str
    previous_replicas: int
    previous_revision: str
    current_replicas: int
    reason: str
    status: str
    proposed_by: str
    approved_by: str | None = None
    detail: str
    created_at: datetime
    executed_at: datetime | None = None


class ExecutionReadinessOut(BaseModel):
    kubernetes_reachable: bool
    controller_status: str
    provenance: DataProvenance
    pending_approvals: int
    active_executions: int
    succeeded_executions: int
    failed_executions: int
    rolled_back_executions: int
    policy: ExecutionPolicyConfigOut
    notes: list[str] = Field(default_factory=list)


class ExecutionOverviewOut(BaseModel):
    readiness: ExecutionReadinessOut
    plans: list[ExecutionPlanOut] = Field(default_factory=list)
    runs: list[ExecutionRunOut] = Field(default_factory=list)
    rollbacks: list[ExecutionRollbackOut] = Field(default_factory=list)
    audits: list[ExecutionAuditOut] = Field(default_factory=list)
