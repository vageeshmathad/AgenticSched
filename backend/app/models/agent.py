"""SQLAlchemy ORM models for Phase 8 Agentic AI Supervisor."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AgentDecisionRecord(Base):
    """Persisted supervisory decision cycle record with provenance and audit metadata."""

    __tablename__ = "agent_decisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    trigger: Mapped[str] = mapped_column(String(64), nullable=False)
    scenario: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    decision_mode: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # deterministic_fallback | llm_assisted
    llm_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="rule_fallback")
    llm_model: Mapped[str | None] = mapped_column(String(64), nullable=True)

    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="running", index=True
    )  # running|completed|cancelled|failed|insufficient_evidence|infeasible
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    situation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="info")
    confidence_level: Mapped[str] = mapped_column(String(32), nullable=False)

    affected_services_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    relevant_classes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    workflow_steps_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    candidate_comparisons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentObservationRecord(Base):
    """Typed observation item captured during a supervisor decision cycle."""

    __tablename__ = "agent_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    value_json: Mapped[str] = mapped_column(Text, nullable=False, default="null")
    unit: Mapped[str | None] = mapped_column(String(24), nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    provenance: Mapped[str] = mapped_column(String(24), nullable=False)
    freshness_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AgentToolCallRecord(Base):
    """Auditable typed tool execution log within a decision cycle."""

    __tablename__ = "agent_tool_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    input_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    output_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # ok|error|rejected
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    called_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AgentRecommendationRecord(Base):
    """Validated human-reviewable recommendation (proposal-only, never executes K8s)."""

    __tablename__ = "agent_recommendations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    decision_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="draft", index=True
    )  # draft|awaiting_review|approved|rejected|expired|superseded
    action_type: Mapped[str] = mapped_column(String(48), nullable=False)
    optimization_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    solution_key: Mapped[str | None] = mapped_column(String(48), nullable=True)

    feasible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence_level: Mapped[str] = mapped_column(String(32), nullable=False)

    checkout_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    sla_violation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_replicas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_migrations: Mapped[int | None] = mapped_column(Integer, nullable=True)

    expected_delta_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    validation_results_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    uncertainty_notes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    proposal_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


class AgentReviewRecord(Base):
    """Human-in-the-loop approval or rejection audit record."""

    __tablename__ = "agent_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    decision_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(24), nullable=False)  # approved|rejected
    reviewer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AgentPolicyRecord(Base):
    """Deterministic operational thresholds and scenario policy rules."""

    __tablename__ = "agent_policies"

    scenario: Mapped[str] = mapped_column(String(64), primary_key=True)
    cpu_high_pct: Mapped[float] = mapped_column(Float, nullable=False, default=75.0)
    mem_high_pct: Mapped[float] = mapped_column(Float, nullable=False, default=80.0)
    latency_sla_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    intf_high_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    max_migrations: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    recommendation_ttl_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=600)
    protect_checkout: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    policy_summary: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
