"""SQLAlchemy ORM models for Phase 10 Controlled Kubernetes Execution Engine."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ExecutionPlanRecord(Base):
    """Auditable execution plan derived from an approved Phase 7/8 recommendation."""

    __tablename__ = "execution_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_recommendation_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_optimization_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_namespace: Mapped[str] = mapped_column(String(64), nullable=False)
    target_deployment: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False, default="scale_deployment")

    current_replicas: Mapped[int] = mapped_column(Integer, nullable=False)
    proposed_replicas: Mapped[int] = mapped_column(Integer, nullable=False)
    current_revision: Mapped[str] = mapped_column(String(32), nullable=False, default="1")
    resource_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    expected_resource_impact_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sla_implications: Mapped[str] = mapped_column(Text, nullable=False, default="")
    risk_classification: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    rollback_strategy: Mapped[str] = mapped_column(Text, nullable=False)

    plan_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="awaiting_approval", index=True
    )
    validation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ExecutionValidationRecord(Base):
    """Persisted 16-point pre-execution validation result."""

    __tablename__ = "execution_validations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    check_name: Mapped[str] = mapped_column(String(64), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ExecutionApprovalRecord(Base):
    """RBAC-verified approval or rejection bound to exact plan_hash."""

    __tablename__ = "execution_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    plan_hash_at_decision: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)  # approved|rejected
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ExecutionRunRecord(Base):
    """Execution run with idempotency key, pre/post metrics, and live K8s confirmation."""

    __tablename__ = "execution_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="executing", index=True
    )  # executing|succeeded|failed|rolled_back|cancelled
    pre_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    post_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    k8s_response_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionStepRecord(Base):
    """Step-by-step progress within an execution run."""

    __tablename__ = "execution_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    step_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ExecutionAuditRecord(Base):
    """Immutable audit log of all execution lifecycle events."""

    __tablename__ = "execution_audits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)  # ok|blocked|failed
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class ExecutionRollbackRecord(Base):
    """Explicitly proposed and authorized rollback to a recorded prior replica/revision state."""

    __tablename__ = "execution_rollbacks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target_namespace: Mapped[str] = mapped_column(String(64), nullable=False)
    target_deployment: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_replicas: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_revision: Mapped[str] = mapped_column(String(32), nullable=False)
    current_replicas: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="awaiting_approval", index=True
    )  # awaiting_approval|approved|rejected|executing|succeeded|failed
    proposed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
