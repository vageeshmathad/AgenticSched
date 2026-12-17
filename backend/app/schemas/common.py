"""Shared Pydantic schemas and strict provenance contracts."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class DataProvenance(StrEnum):
    """Explicit origin classification for every API metric and dataset."""

    ACTUAL = "actual"
    SIMULATED = "simulated"
    SYNTHETIC = "synthetic"
    BLUEPRINT = "blueprint"
    UNAVAILABLE = "unavailable"


class HealthResponse(BaseModel):
    """Liveness response."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    uptime_seconds: float
    provenance: DataProvenance = DataProvenance.ACTUAL


class ReadinessCheck(BaseModel):
    """Individual subsystem readiness check."""

    name: str
    ready: bool
    detail: str


class ReadinessResponse(BaseModel):
    """Readiness probe across database and configured integrations."""

    status: Literal["ready", "degraded"]
    timestamp: datetime
    checks: list[ReadinessCheck]
    provenance: DataProvenance = DataProvenance.ACTUAL


class HostRuntimeMetrics(BaseModel):
    """Real control-plane host resource readings via psutil."""

    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_total_mb: float
    cpu_count_logical: int
    provenance: DataProvenance = DataProvenance.ACTUAL


PhaseStatusLiteral = Literal[
    "completed",
    "in_progress",
    "pending",
    "blocked",
    "partially_verified",
]


class PhaseStatusItem(BaseModel):
    """Readiness state of a single implementation phase."""

    phase: int
    name: str
    status: PhaseStatusLiteral
    summary: str
    verification_note: str | None = None
    runtime_note: str | None = None
    module_path: str | None = None
    module_label: str | None = None


class AuditEventOut(BaseModel):
    """Serialized control-plane audit event."""

    id: int
    event_type: str
    source: str
    severity: str
    message: str
    created_at: datetime


class SystemStatusResponse(BaseModel):
    """Comprehensive Phase 1 control-plane status."""

    app_name: str
    version: str
    environment: str
    current_phase: int
    uptime_seconds: float
    database_connected: bool
    kubernetes_reachable: bool
    prometheus_reachable: bool
    llm_provider: str
    llm_key_configured: bool
    host_metrics: HostRuntimeMetrics
    phases: list[PhaseStatusItem]
    recent_events: list[AuditEventOut]
    provenance: DataProvenance = DataProvenance.ACTUAL


class ClusterNodeOut(BaseModel):
    """Kubernetes cluster node summary."""

    name: str
    role: str
    ready: bool
    kubelet_version: str
    os_image: str
    cpu_capacity: str
    memory_capacity: str


class ClusterPodOut(BaseModel):
    """Kubernetes pod summary."""

    name: str
    namespace: str
    node_name: str | None
    phase: str
    ready: bool


class ClusterOverviewResponse(BaseModel):
    """Live Kubernetes cluster probe response."""

    reachable: bool
    context: str
    namespace: str
    cluster_status: Literal["connected", "unreachable"]
    message: str
    node_count: int
    pod_count: int
    nodes: list[ClusterNodeOut]
    pods: list[ClusterPodOut]
    checked_at: datetime
    provenance: DataProvenance


class MicroserviceBlueprint(BaseModel):
    """Planned e-commerce microservice architectural definition."""

    id: str
    name: str
    tier: Literal["gateway", "core", "critical", "background"]
    criticality: Literal["critical", "high", "normal", "deferrable"]
    chains: list[str]
    deployed: bool = False
    target_phase: int = 2
    description: str


class ServiceChainStep(BaseModel):
    """Directed edge in a service chain."""

    from_service: str
    to_service: str
    parallel_group: str | None = None


class ServiceChainBlueprint(BaseModel):
    """Planned e-commerce request chain definition."""

    id: str
    name: str
    priority_class: Literal["critical", "high", "normal", "low"]
    target_sla_ms: int | None
    services: list[str]
    edges: list[ServiceChainStep]
    notes: str


class ServiceRegistryResponse(BaseModel):
    """Service registry and planned service chains."""

    deployed_count: int
    blueprint_count: int
    services: list[MicroserviceBlueprint]
    chains: list[ServiceChainBlueprint]
    provenance: DataProvenance
    note: str


class OptimizerWeights(BaseModel):
    """Weights for F = w1*J_SLA + w2*J_intf + w3*J_bal + w4*J_cost + w5*J_mig."""

    sla: float = Field(ge=0.0, le=1.0)
    interference: float = Field(ge=0.0, le=1.0)
    balance: float = Field(ge=0.0, le=1.0)
    cost: float = Field(ge=0.0, le=1.0)
    migration: float = Field(ge=0.0, le=1.0)


class PlatformSettingsPayload(BaseModel):
    """Persisted operational settings."""

    monitoring_interval_sec: int = Field(ge=1, le=300)
    agent_mode: Literal["disabled", "approval_required", "autonomous"]
    llm_provider: Literal["rule_fallback", "openai", "gemini", "anthropic", "ollama"]
    checkout_sla_ms: int = Field(ge=50, le=10000)
    max_background_deferral_sec: int = Field(ge=10, le=3600)
    rescheduling_cooldown_sec: int = Field(ge=5, le=3600)
    migration_budget_per_cycle: int = Field(ge=0, le=20)
    theme_preference: Literal["dark", "light"]
    optimizer_weights: OptimizerWeights


class ModuleStatusResponse(BaseModel):
    """Honest status contract for Phase 2-11 engines not yet activated."""

    module: str
    title: str
    target_phase: int
    status: Literal["active", "pending_phase"]
    data_provenance: DataProvenance
    message: str
    planned_capabilities: list[str]
    items: list[dict] = Field(default_factory=list)
