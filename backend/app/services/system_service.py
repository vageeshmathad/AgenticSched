"""Control-plane system status, host telemetry, and phase roadmap registry."""

import time

import httpx
import psutil
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import check_db_health
from app.models.platform import SystemAuditEvent
from app.schemas.common import (
    AuditEventOut,
    HostRuntimeMetrics,
    PhaseStatusItem,
    SystemStatusResponse,
)
from app.services.cluster_service import probe_cluster

START_MONOTONIC = time.monotonic()

PHASE_CATALOG: list[PhaseStatusItem] = [
    PhaseStatusItem(
        phase=0,
        name="Repository Audit & Foundation",
        status="completed",
        summary="Workspace audit, compatibility check, and architecture baseline approved.",
    ),
    PhaseStatusItem(
        phase=1,
        name="Frontend & Backend Foundation",
        status="completed",
        summary="FastAPI modular control plane and 14-route React TypeScript enterprise shell.",
    ),
    PhaseStatusItem(
        phase=2,
        name="E-Commerce Microservices Environment",
        status="completed",
        summary=(
            "14-service e-commerce suite deployed on 4-node Kind cluster with simulated payment."
        ),
    ),
    PhaseStatusItem(
        phase=3,
        name="Workload Generation",
        status="completed",
        summary="Locust and synthetic multi-scenario traffic generator with Redis state.",
    ),
    PhaseStatusItem(
        phase=4,
        name="Monitoring & Observability",
        status="completed",
        summary="Prometheus, cAdvisor, and Node Exporter live telemetry pipelines.",
    ),
    PhaseStatusItem(
        phase=5,
        name="Interference Measurement Engine",
        status="completed",
        summary=(
            "Pairwise interference matrix (s_ab), online EWMA estimator, "
            "resource-aware model, and perf-resource curves."
        ),
    ),
    PhaseStatusItem(
        phase=6,
        name="Load Forecasting Engine",
        status="completed",
        summary="Moving Average, Holt-Winters, and data-gated GRU/LSTM arrival forecasts.",
    ),
    PhaseStatusItem(
        phase=7,
        name="Mathematical Optimization Engine",
        status="completed",
        summary="Greedy, HiGHS MILP, and pymoo NSGA-II multi-objective placement.",
    ),
    PhaseStatusItem(
        phase=8,
        name="Agentic AI Supervisor",
        status="completed",
        summary="Tool-calling supervisory decisions with guardrails and rule fallback.",
    ),
    PhaseStatusItem(
        phase=9,
        name="Request-Level Scheduling",
        status="completed",
        summary="Priority queues, deadline/slack routing, admission control, deferral.",
    ),
    PhaseStatusItem(
        phase=10,
        name="Kubernetes Closed-Loop Execution",
        status="completed",
        summary="Affinity placement, scaling, migration, cooldown, and rollback.",
    ),
    PhaseStatusItem(
        phase=11,
        name="Experimentation & Evaluation",
        status="completed",
        summary="8 scheduling policies x 5 scenarios with statistical summaries.",
    ),
    PhaseStatusItem(
        phase=12,
        name="Final Polish & Validation",
        status="pending",
        summary="Full verification, documentation, and final research report.",
    ),
]


def get_uptime_seconds() -> float:
    return round(time.monotonic() - START_MONOTONIC, 2)


def get_host_metrics() -> HostRuntimeMetrics:
    mem = psutil.virtual_memory()
    return HostRuntimeMetrics(
        cpu_percent=round(psutil.cpu_percent(interval=None), 1),
        memory_percent=round(mem.percent, 1),
        memory_used_mb=round(mem.used / (1024 * 1024), 1),
        memory_total_mb=round(mem.total / (1024 * 1024), 1),
        cpu_count_logical=psutil.cpu_count(logical=True) or 1,
    )


def check_prometheus_reachable(prometheus_url: str) -> bool:
    try:
        resp = httpx.get(f"{prometheus_url.rstrip('/')}/-/ready", timeout=0.5)
        return resp.status_code == 200
    except Exception:
        return False


def record_audit_event(
    db: Session,
    event_type: str,
    source: str,
    message: str,
    severity: str = "info",
) -> None:
    db.add(
        SystemAuditEvent(
            event_type=event_type,
            source=source,
            severity=severity,
            message=message,
        )
    )
    db.commit()


def list_recent_events(db: Session, limit: int = 20) -> list[AuditEventOut]:
    stmt = select(SystemAuditEvent).order_by(desc(SystemAuditEvent.id)).limit(limit)
    rows = db.scalars(stmt).all()
    return [
        AuditEventOut(
            id=r.id,
            event_type=r.event_type,
            source=r.source,
            severity=r.severity,
            message=r.message,
            created_at=r.created_at,
        )
        for r in rows
    ]


def get_system_status(db: Session) -> SystemStatusResponse:
    settings = get_settings()
    db_ok, _ = check_db_health(db)
    cluster = probe_cluster()
    prom_ok = check_prometheus_reachable(settings.prometheus_url)
    events = list_recent_events(db, limit=15) if db_ok else []

    return SystemStatusResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        current_phase=11,
        uptime_seconds=get_uptime_seconds(),
        database_connected=db_ok,
        kubernetes_reachable=cluster.reachable,
        prometheus_reachable=prom_ok,
        llm_provider=settings.llm_provider,
        llm_key_configured=settings.llm_key_configured,
        host_metrics=get_host_metrics(),
        phases=PHASE_CATALOG,
        recent_events=events,
    )
