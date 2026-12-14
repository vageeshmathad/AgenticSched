"""Monitoring & Observability API endpoints (Phase 4)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.monitoring.prometheus_client import PrometheusClient
from app.monitoring.service import (
    get_chain_metrics,
    get_historical_metrics,
    get_monitoring_overview,
    get_monitoring_targets,
    get_node_metrics,
    get_pod_metrics,
    get_request_summary,
    get_service_metrics,
)
from app.schemas.common import DataProvenance, ModuleStatusResponse
from app.schemas.monitoring import (
    MonitoringOverviewResponse,
    MonitoringTargetOut,
    NodeMetricOut,
    PodMetricOut,
    RequestSummaryOut,
    ServiceChainMetricOut,
    ServiceMetricOut,
    TimeWindowLiteral,
)

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])
DbSession = Annotated[Session, Depends(get_db)]
WindowQuery = Annotated[TimeWindowLiteral, Query()]


@router.get("/status", response_model=ModuleStatusResponse)
def get_monitoring_status() -> ModuleStatusResponse:
    prom_ok = PrometheusClient().is_ready()
    return ModuleStatusResponse(
        module="monitoring",
        title="Live Monitoring & Observability",
        target_phase=4,
        status="active",
        data_provenance=DataProvenance.ACTUAL if prom_ok else DataProvenance.UNAVAILABLE,
        message=(
            "Prometheus, Node Exporter, and cAdvisor telemetry pipelines active."
            if prom_ok
            else "Prometheus currently unreachable; infrastructure metrics marked unavailable."
        ),
        planned_capabilities=[
            "Real-time CPU, memory, network & disk I/O telemetry",
            "P95 latency, SLA violation rate, error rate & in-flight requests",
            "Explicit distinction between unavailable and zero-valued metrics",
        ],
        items=[],
    )


@router.get("/overview", response_model=MonitoringOverviewResponse)
def read_monitoring_overview(
    db: DbSession,
    window: WindowQuery = "5m",
) -> MonitoringOverviewResponse:
    return get_monitoring_overview(db, window=window)


@router.post("/collect", response_model=MonitoringOverviewResponse)
def trigger_monitoring_collect(
    db: DbSession,
    window: WindowQuery = "5m",
) -> MonitoringOverviewResponse:
    return get_monitoring_overview(db, window=window, persist=True)


@router.get("/nodes", response_model=list[NodeMetricOut])
def read_node_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> list[NodeMetricOut]:
    return get_node_metrics(db, window=window)


@router.get("/pods", response_model=list[PodMetricOut])
def read_pod_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> list[PodMetricOut]:
    return get_pod_metrics(db, window=window)


@router.get("/services", response_model=list[ServiceMetricOut])
def read_service_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> list[ServiceMetricOut]:
    return get_service_metrics(db, window=window)


@router.get("/requests", response_model=RequestSummaryOut)
def read_request_throughput(
    db: DbSession,
    window: WindowQuery = "5m",
) -> RequestSummaryOut:
    return get_request_summary(db, window=window)


@router.get("/latency", response_model=RequestSummaryOut)
def read_latency_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> RequestSummaryOut:
    return get_request_summary(db, window=window)


@router.get("/errors", response_model=RequestSummaryOut)
def read_error_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> RequestSummaryOut:
    return get_request_summary(db, window=window)


@router.get("/chains", response_model=list[ServiceChainMetricOut])
def read_chain_metrics(
    db: DbSession,
    window: WindowQuery = "5m",
) -> list[ServiceChainMetricOut]:
    return get_chain_metrics(db, window=window)


@router.get("/history")
def read_monitoring_history(
    db: DbSession,
    window: WindowQuery = "15m",
) -> dict:
    return get_historical_metrics(db, window=window)


@router.get("/targets", response_model=list[MonitoringTargetOut])
def read_monitoring_targets(db: DbSession) -> list[MonitoringTargetOut]:
    return get_monitoring_targets(db)
