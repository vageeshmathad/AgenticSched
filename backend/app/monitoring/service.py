"""Facade services for modular Phase 4 monitoring endpoints."""

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.monitoring import MonitoringSnapshotRecord
from app.monitoring.collector import collect_monitoring_snapshot
from app.monitoring.prometheus_client import PrometheusClient
from app.schemas.monitoring import (
    HistoricalPointOut,
    MonitoringOverviewResponse,
    MonitoringTargetOut,
    NodeMetricOut,
    PodMetricOut,
    RequestSummaryOut,
    ServiceChainMetricOut,
    ServiceMetricOut,
    TimeWindowLiteral,
)


def get_monitoring_overview(
    db: Session,
    window: TimeWindowLiteral = "5m",
    *,
    persist: bool = False,
    prom_client: PrometheusClient | None = None,
) -> MonitoringOverviewResponse:
    return collect_monitoring_snapshot(db, window=window, persist=persist, prom_client=prom_client)


def get_node_metrics(
    db: Session,
    window: TimeWindowLiteral = "5m",
    prom_client: PrometheusClient | None = None,
) -> list[NodeMetricOut]:
    return collect_monitoring_snapshot(db, window=window, prom_client=prom_client).nodes


def get_pod_metrics(
    db: Session,
    window: TimeWindowLiteral = "5m",
    prom_client: PrometheusClient | None = None,
) -> list[PodMetricOut]:
    return collect_monitoring_snapshot(db, window=window, prom_client=prom_client).pods


def get_service_metrics(
    db: Session,
    window: TimeWindowLiteral = "5m",
    prom_client: PrometheusClient | None = None,
) -> list[ServiceMetricOut]:
    return collect_monitoring_snapshot(db, window=window, prom_client=prom_client).services


def get_request_summary(
    db: Session,
    window: TimeWindowLiteral = "5m",
    prom_client: PrometheusClient | None = None,
) -> RequestSummaryOut:
    return collect_monitoring_snapshot(db, window=window, prom_client=prom_client).cluster_summary


def get_chain_metrics(
    db: Session,
    window: TimeWindowLiteral = "5m",
    prom_client: PrometheusClient | None = None,
) -> list[ServiceChainMetricOut]:
    return collect_monitoring_snapshot(db, window=window, prom_client=prom_client).chains


def get_monitoring_targets(
    db: Session,
    prom_client: PrometheusClient | None = None,
) -> list[MonitoringTargetOut]:
    return collect_monitoring_snapshot(db, window="5m", prom_client=prom_client).targets


def get_historical_metrics(
    db: Session,
    window: TimeWindowLiteral = "15m",
    prom_client: PrometheusClient | None = None,
) -> dict:
    snap = collect_monitoring_snapshot(db, window=window, prom_client=prom_client)
    persisted_rows = db.scalars(
        select(MonitoringSnapshotRecord)
        .order_by(desc(MonitoringSnapshotRecord.recorded_at))
        .limit(60)
    ).all()
    persisted = [
        HistoricalPointOut(
            timestamp=r.recorded_at,
            cpu_percent=r.cluster_cpu_percent,
            memory_percent=r.cluster_memory_percent,
            rps=r.total_rps,
            mean_latency_ms=r.mean_latency_ms,
            p95_latency_ms=r.p95_latency_ms,
            error_rate=r.error_rate,
        )
        for r in reversed(persisted_rows)
    ]
    return {
        "window": window,
        "provenance": snap.provenance,
        "prometheus_series": snap.history,
        "persisted_snapshots": persisted,
    }
