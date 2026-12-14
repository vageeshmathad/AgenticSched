"""Typed Pydantic contracts for Phase 4 Monitoring and Observability."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import DataProvenance

TimeWindowLiteral = Literal["1m", "5m", "15m", "1h"]


class MonitoringTargetOut(BaseModel):
    """Individual Prometheus scrape target health."""

    job: str
    instance: str
    health: Literal["up", "down", "unknown"]
    last_scrape: str | None = None
    last_error: str | None = None
    scrape_interval: str | None = None


class MonitoringFreshnessOut(BaseModel):
    """Data freshness and scrape source availability status."""

    prometheus_reachable: bool
    prometheus_url: str
    targets_up: int
    targets_down: int
    targets_total: int
    latest_scrape_age_sec: float | None
    fresh: bool
    collected_at: datetime
    warnings: list[str] = Field(default_factory=list)


class NodeMetricOut(BaseModel):
    """Infrastructure telemetry for a Kubernetes node (Node Exporter)."""

    node: str
    role: str
    ready: bool
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_used_mb: float | None = None
    memory_total_mb: float | None = None
    network_rx_bps: float | None = None
    network_tx_bps: float | None = None
    disk_read_bps: float | None = None
    disk_write_bps: float | None = None


class PodMetricOut(BaseModel):
    """Container telemetry (cAdvisor) joined with Kubernetes Pod status."""

    pod: str
    service: str
    node: str | None = None
    phase: str
    ready: bool
    restarts: int = 0
    cpu_cores: float | None = None
    memory_mb: float | None = None
    network_rx_bps: float | None = None
    network_tx_bps: float | None = None
    fs_read_bps: float | None = None
    fs_write_bps: float | None = None


class ServiceMetricOut(BaseModel):
    """Application-level performance metrics for one microservice."""

    service: str
    desired_replicas: int = 1
    ready_replicas: int = 0
    request_count: float | None = None
    rps: float | None = None
    mean_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    error_count: float | None = None
    error_rate: float | None = None
    in_flight: float | None = None


class ServiceChainMetricOut(BaseModel):
    """End-to-end latency and SLA status for a service chain."""

    chain: str
    priority_class: str
    sla_target_ms: int | None = None
    request_count: float | None = None
    rps: float | None = None
    mean_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    sla_breached: bool = False


class ServiceEdgeTrafficOut(BaseModel):
    """Measured service-to-service traffic volume."""

    source_service: str
    target_service: str
    request_count: float
    rps: float | None = None
    error_count: float = 0.0


class RequestSummaryOut(BaseModel):
    """Aggregate application request throughput, latency, and error metrics."""

    window: TimeWindowLiteral
    total_requests: float | None = None
    throughput_rps: float | None = None
    mean_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    error_count: float | None = None
    error_rate: float | None = None
    provenance: DataProvenance


class HistoricalPointOut(BaseModel):
    """Single point on a historical monitoring time series."""

    timestamp: datetime
    cpu_percent: float | None = None
    memory_percent: float | None = None
    rps: float | None = None
    mean_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    error_rate: float | None = None


class MonitoringAlertOut(BaseModel):
    """Real threshold or health alert derived from collected telemetry."""

    severity: Literal["critical", "warning", "info"]
    source: str
    title: str
    detail: str


class MonitoringOverviewResponse(BaseModel):
    """Complete Phase 4 monitoring payload distinguishing infrastructure vs app telemetry."""

    window: TimeWindowLiteral
    provenance: DataProvenance
    freshness: MonitoringFreshnessOut
    cluster_summary: RequestSummaryOut
    cluster_cpu_percent: float | None = None
    cluster_memory_percent: float | None = None
    cluster_network_rx_bps: float | None = None
    cluster_network_tx_bps: float | None = None
    nodes: list[NodeMetricOut] = Field(default_factory=list)
    pods: list[PodMetricOut] = Field(default_factory=list)
    services: list[ServiceMetricOut] = Field(default_factory=list)
    chains: list[ServiceChainMetricOut] = Field(default_factory=list)
    service_edges: list[ServiceEdgeTrafficOut] = Field(default_factory=list)
    targets: list[MonitoringTargetOut] = Field(default_factory=list)
    history: list[HistoricalPointOut] = Field(default_factory=list)
    alerts: list[MonitoringAlertOut] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
