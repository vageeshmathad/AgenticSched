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

def build_phase_statuses(
    *,
    kubernetes_reachable: bool,
    kubernetes_pods: int,
    prometheus_reachable: bool,
    llm_provider: str,
    llm_key_configured: bool,
) -> list[PhaseStatusItem]:
    """Build accurate, runtime-aware roadmap statuses for Phases 0-12."""
    k8s_deployed = kubernetes_reachable and kubernetes_pods > 0
    k8s_pod_note = (
        f"Live on Kind ({kubernetes_pods} pods in ecommerce)."
        if k8s_deployed
        else (
            "Kind reachable, but 0 pods deployed in ecommerce."
            if kubernetes_reachable
            else "Kind cluster unreachable — live deployment & chain checks skipped."
        )
    )
    agent_runtime = (
        f"Proposal-only ({llm_provider}); zero autonomous K8s execution."
        if llm_key_configured
        else "Proposal-only in rule_fallback mode (no LLM key); zero autonomous K8s execution."
    )

    return [
        PhaseStatusItem(
            phase=0,
            name="Repository Audit & Foundation",
            status="completed",
            summary="Workspace audit, toolchain checks, and architecture ADRs.",
            verification_note="Documented & approved (docs/PHASE_0_AUDIT.md, ARCHITECTURE.md).",
        ),
        PhaseStatusItem(
            phase=1,
            name="Frontend & Backend Foundation",
            status="completed",
            summary="FastAPI control plane, SQLite persistence, and React/TS dashboard.",
            verification_note="Verified via test_api.py, test_services.py, Vitest, and tsc.",
            module_path="/settings",
            module_label="Settings",
        ),
        PhaseStatusItem(
            phase=2,
            name="E-Commerce Microservices Environment",
            status="completed" if k8s_deployed else "partially_verified",
            summary="14-service e-commerce suite and 5 service chains with simulated payment.",
            verification_note=(
                "Code, manifests & 4/4 unit tests pass; Kind deployment in PHASE_2_REPORT.md."
            ),
            runtime_note=k8s_pod_note,
            module_path="/microservices",
            module_label="Microservices",
        ),
        PhaseStatusItem(
            phase=3,
            name="Workload Generation",
            status="completed" if k8s_deployed else "partially_verified",
            summary="5-scenario traffic engine and Locust runner with Redis shared state.",
            verification_note=(
                "Unit/API tests pass (test_workloads.py); Kind Locust run in PHASE_3_REPORT.md."
            ),
            runtime_note=(
                "Gateway reachable for live Locust runs."
                if k8s_deployed
                else "Kind gateway offline — live Locust/Redis tests skipped."
            ),
            module_path="/workloads",
            module_label="Workloads",
        ),
        PhaseStatusItem(
            phase=4,
            name="Monitoring & Observability",
            status="completed" if prometheus_reachable else "partially_verified",
            summary="Prometheus, cAdvisor, and Node Exporter telemetry collector.",
            verification_note=(
                "Collector & offline None guards tested (test_monitoring.py); "
                "31/31 targets in PHASE_4_REPORT.md."
            ),
            runtime_note=(
                "Prometheus reachable for live scrape."
                if prometheus_reachable
                else "Prometheus (127.0.0.1:9090) unreachable — live metrics unavailable."
            ),
            module_path="/monitoring",
            module_label="Live Monitoring",
        ),
        PhaseStatusItem(
            phase=5,
            name="Interference Measurement Engine",
            status="completed" if k8s_deployed else "partially_verified",
            summary="Pairwise slowdown (s_ab), EWMA updates, and R²-gated P-R curves.",
            verification_note=(
                "EWMA, resource model & P-R tests pass; 14/24 Kind cells profiled in "
                "PHASE_5_REPORT.md."
            ),
            runtime_note=(
                "Live contention profiling available."
                if k8s_deployed
                else "Kind gateway offline — live contention profiling skipped."
            ),
            module_path="/interference",
            module_label="Interference Analysis",
        ),
        PhaseStatusItem(
            phase=6,
            name="Load Forecasting Engine",
            status="completed",
            summary="Moving Average, Holt-Winters, and data-gated GRU/LSTM forecasts.",
            verification_note=(
                "Leakage-free split, zero-safe MAPE & test_forecasting.py pass; "
                "evaluated on synthetic flash_sale."
            ),
            runtime_note=(
                "Runs on persisted snapshots or synthetic traces; live series depend on Phase 4."
            ),
            module_path="/forecasting",
            module_label="Load Forecasting",
        ),
        PhaseStatusItem(
            phase=7,
            name="Mathematical Optimization Engine",
            status="completed",
            summary="Proposal-only Greedy, HiGHS MILP, and NSGA-II placement solvers.",
            verification_note=(
                "test_optimization.py passes; 5-scenario Pareto evaluation in PHASE_7_REPORT.md."
            ),
            runtime_note=(
                "Proposal-only (no K8s mutations); HiGHS MILP active; live context needs Kind."
            ),
            module_path="/optimization",
            module_label="Optimization Engine",
        ),
        PhaseStatusItem(
            phase=8,
            name="Agentic AI Supervisor",
            status="completed",
            summary="Proposal-only supervisor with 11 whitelisted tools and 11 guardrails.",
            verification_note=(
                "test_agent.py passes (tools, guardrails, RBAC, prompt-injection & fallback)."
            ),
            runtime_note=agent_runtime,
            module_path="/agentic-ai",
            module_label="Agentic AI",
        ),
        PhaseStatusItem(
            phase=9,
            name="Request-Level Scheduling",
            status="completed",
            summary="6-class routing, bounded queues, 5 policies, and parallel DAG tracing.",
            verification_note=(
                "11/11 tests pass (test_scheduling.py); 5-policy synthetic benchmark evaluated."
            ),
            runtime_note="In-process queue active; live_gateway mode requires Kind gateway.",
            module_path="/scheduling",
            module_label="Request Scheduling",
        ),
        PhaseStatusItem(
            phase=10,
            name="Kubernetes Execution & Closed-Loop Integration",
            status="completed" if kubernetes_reachable else "partially_verified",
            summary="Human-approved Deployment scaling & rollback with 16-point validator.",
            verification_note=(
                "RBAC, SHA-256 plan binding & mocked K8s tests pass; live scale in "
                "PHASE_10_REPORT.md."
            ),
            runtime_note=(
                "Kind API reachable; human JWT approval required for scale/rollback "
                "(no pod migration)."
                if kubernetes_reachable
                else "Kind cluster unreachable — live scale/rollback skipped "
                "(human approval required; no pod migration)."
            ),
            module_path="/execution",
            module_label="Execution Control",
        ),
        PhaseStatusItem(
            phase=11,
            name="Experimentation & Evaluation",
            status="completed",
            summary="15-stage observe-only orchestrator and 4-strategy x 5-scenario benchmark.",
            verification_note=(
                "10/10 orchestration suites pass "
                "(lease recovery, confounders, synthetic benchmark)."
            ),
            runtime_note="Defaults to observe_only; preserves Phase 10 human approval for K8s.",
            module_path="/experiments",
            module_label="Orchestration & Experiments",
        ),
        PhaseStatusItem(
            phase=12,
            name="Final Polish & Validation",
            status="pending",
            summary="Full-platform end-to-end verification and final research report.",
            verification_note="Pending final full-cluster validation (DEVELOPMENT_STATUS.md).",
            module_path="/evaluation",
            module_label="Evaluation & Reports",
        ),
    ]


PHASE_CATALOG: list[PhaseStatusItem] = build_phase_statuses(
    kubernetes_reachable=False,
    kubernetes_pods=0,
    prometheus_reachable=False,
    llm_provider="rule_fallback",
    llm_key_configured=False,
)


def get_phase_statuses() -> list[PhaseStatusItem]:
    """Compute current phase roadmap statuses from live infrastructure probes."""
    settings = get_settings()
    cluster = probe_cluster()
    prom_ok = check_prometheus_reachable(settings.prometheus_url)
    return build_phase_statuses(
        kubernetes_reachable=cluster.reachable,
        kubernetes_pods=cluster.pod_count,
        prometheus_reachable=prom_ok,
        llm_provider=settings.llm_provider,
        llm_key_configured=settings.llm_key_configured,
    )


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
        resp = httpx.get(f"{prometheus_url.rstrip('/')}/-/ready", timeout=2.0)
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

    phases = build_phase_statuses(
        kubernetes_reachable=cluster.reachable,
        kubernetes_pods=cluster.pod_count,
        prometheus_reachable=prom_ok,
        llm_provider=settings.llm_provider,
        llm_key_configured=settings.llm_key_configured,
    )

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
        phases=phases,
        recent_events=events,
    )
