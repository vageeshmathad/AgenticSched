"""Observation Layer, Situation Assessment Engine, and Deterministic Confidence Scoring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.forecasting.service import get_latest_class_forecasts
from app.interference.service import get_interference_overview
from app.models.agent import AgentPolicyRecord
from app.monitoring.collector import collect_monitoring_snapshot
from app.schemas.agent import (
    ConfidenceLevelLiteral,
    ObservationItemOut,
    SituationAssessmentOut,
    SituationTypeLiteral,
)
from app.schemas.common import DataProvenance
from app.services.cluster_service import probe_cluster
from app.services.service_catalog import SERVICE_CHAIN_BLUEPRINTS
from app.services.workload_service import get_workload_overview


@dataclass(slots=True)
class ObservationBundle:
    """Typed observations paired with raw service snapshots for downstream tools."""

    assessment: SituationAssessmentOut
    cluster: Any
    monitoring: Any
    workloads: Any
    interference: Any
    forecasts: list[Any]


def collect_and_assess(
    db: Session,
    policy: AgentPolicyRecord,
    scenario: str,
    *,
    source: str = "auto",
) -> ObservationBundle:
    """Gather telemetry cleanly without zero-filling missing values, then assess situation."""
    now = datetime.now(UTC)
    cluster = probe_cluster()
    monitoring = collect_monitoring_snapshot(db, window="5m", persist=False)
    workloads = get_workload_overview(db, limit=10)
    interference = get_interference_overview(db)
    forecasts = get_latest_class_forecasts(db)

    freshness_sec = monitoring.freshness.latest_scrape_age_sec
    mon_prov = (
        DataProvenance.ACTUAL
        if monitoring.freshness.prometheus_reachable
        else DataProvenance.UNAVAILABLE
    )

    # Extract key metrics while preserving None if unavailable
    node_cpus = [n.cpu_percent for n in monitoring.nodes if n.cpu_percent is not None]
    node_mems = [n.memory_percent for n in monitoring.nodes if n.memory_percent is not None]
    max_cpu_pct = max(node_cpus) if node_cpus else None
    max_mem_pct = max(node_mems) if node_mems else None
    unready_workers = [
        n.name for n in cluster.nodes if (not n.ready) and n.role != "control-plane"
    ]
    unready_pods = [p.name for p in cluster.pods if not p.ready]
    restarts_total = sum(p.restarts for p in monitoring.pods)

    checkout_chain = next(
        (c for c in monitoring.chains if c.chain == "checkout"), None
    )
    checkout_p95_ms = checkout_chain.p95_latency_ms if checkout_chain else None
    checkout_sla_ms = 600.0
    for bp in SERVICE_CHAIN_BLUEPRINTS:
        if bp.id == "checkout" and bp.target_sla_ms:
            checkout_sla_ms = float(bp.target_sla_ms)

    measured_cells = [
        c for c in interference.matrix.cells if (c.online_s_ab or c.offline_s_ab) is not None
    ]
    total_cells = len(interference.matrix.cells)
    max_s_ab = (
        max(
            abs(c.online_s_ab if c.online_s_ab is not None else c.offline_s_ab or 0.0)
            for c in measured_cells
        )
        if measured_cells
        else None
    )

    fc_checkout = next((f for f in forecasts if f.request_class == "checkout"), None)
    fc_peak_total = (
        round(sum(f.peak_predicted_rps or 0.0 for f in forecasts), 2) if forecasts else None
    )

    observations: list[ObservationItemOut] = [
        ObservationItemOut(
            category="cluster",
            metric_key="cluster_reachable",
            value=cluster.reachable,
            source="kubernetes_api",
            provenance=cluster.provenance,
            freshness_sec=0.0 if cluster.reachable else None,
            available=cluster.reachable,
            observed_at=now,
        ),
        ObservationItemOut(
            category="nodes",
            metric_key="max_node_cpu_percent",
            value=round(max_cpu_pct, 2) if max_cpu_pct is not None else None,
            unit="%",
            source="prometheus_node_exporter",
            provenance=mon_prov,
            freshness_sec=freshness_sec,
            available=max_cpu_pct is not None,
            observed_at=now,
        ),
        ObservationItemOut(
            category="nodes",
            metric_key="max_node_memory_percent",
            value=round(max_mem_pct, 2) if max_mem_pct is not None else None,
            unit="%",
            source="prometheus_node_exporter",
            provenance=mon_prov,
            freshness_sec=freshness_sec,
            available=max_mem_pct is not None,
            observed_at=now,
        ),
        ObservationItemOut(
            category="monitoring",
            metric_key="total_rps",
            value=monitoring.cluster_summary.throughput_rps,
            unit="rps",
            source="prometheus_gateway_metrics",
            provenance=mon_prov,
            freshness_sec=freshness_sec,
            available=monitoring.cluster_summary.throughput_rps is not None,
            observed_at=now,
        ),
        ObservationItemOut(
            category="chains",
            metric_key="checkout_p95_latency_ms",
            value=checkout_p95_ms,
            unit="ms",
            source="prometheus_gateway_chain",
            provenance=mon_prov,
            freshness_sec=freshness_sec,
            available=checkout_p95_ms is not None,
            observed_at=now,
        ),
        ObservationItemOut(
            category="workloads",
            metric_key="active_workload_running",
            value=workloads.active_run is not None,
            source="workload_service",
            provenance=DataProvenance.SIMULATED,
            freshness_sec=0.0,
            available=True,
            observed_at=now,
        ),
        ObservationItemOut(
            category="interference",
            metric_key="max_measured_s_ab",
            value=round(max_s_ab, 4) if max_s_ab is not None else None,
            unit="ratio",
            source="phase5_interference_matrix",
            provenance=(
                DataProvenance.ACTUAL if measured_cells else DataProvenance.UNAVAILABLE
            ),
            freshness_sec=None,
            available=len(measured_cells) > 0,
            observed_at=now,
        ),
        ObservationItemOut(
            category="forecasting",
            metric_key="forecasted_peak_total_rps",
            value=fc_peak_total,
            unit="rps",
            source="phase6_forecast_engine",
            provenance=(
                forecasts[0].data_provenance if forecasts else DataProvenance.UNAVAILABLE
            ),
            freshness_sec=None,
            available=len(forecasts) > 0,
            observed_at=now,
        ),
    ]

    # Deterministic Evidence Quality Classification
    evidence_reasons: list[str] = []
    confidence: ConfidenceLevelLiteral
    if not cluster.reachable and source == "actual_cluster":
        confidence = "insufficient_evidence"
        evidence_reasons.append(
            "Kubernetes cluster unreachable under source='actual_cluster' — telemetry missing."
        )
    elif not cluster.reachable and not monitoring.freshness.prometheus_reachable:
        if source == "synthetic_experiment":
            confidence = "low_evidence"
            evidence_reasons.append(
                "Running controlled synthetic scenario; live Kubernetes and Prometheus unavailable."
            )
        else:
            confidence = "insufficient_evidence"
            evidence_reasons.append(
                "Both Kubernetes API and Prometheus telemetry are unavailable."
            )
    else:
        score = 0
        if cluster.reachable:
            score += 2
            evidence_reasons.append(f"Kubernetes cluster connected ({cluster.node_count} nodes).")
        if monitoring.freshness.prometheus_reachable and (
            freshness_sec is None or freshness_sec <= 60.0
        ):
            score += 2
            evidence_reasons.append(
                f"Prometheus telemetry fresh ({monitoring.freshness.targets_up}/"
                f"{monitoring.freshness.targets_total} targets UP)."
            )
        else:
            evidence_reasons.append("Prometheus telemetry stale or unreachable.")
        if measured_cells:
            score += 1
            evidence_reasons.append(
                f"Phase 5 interference has {len(measured_cells)}/{total_cells} measured cells."
            )
        else:
            evidence_reasons.append("Phase 5 empirical matrix empty (resource priors active).")
        if forecasts:
            if any(f.data_provenance == DataProvenance.ACTUAL for f in forecasts):
                score += 1
                evidence_reasons.append("Phase 6 actual telemetry forecasts available.")
            else:
                evidence_reasons.append("Phase 6 latest forecasts are synthetic traces.")

        if score >= 5:
            confidence = "high_evidence"
        elif score >= 3:
            confidence = "moderate_evidence"
        elif score >= 1:
            confidence = "low_evidence"
        else:
            confidence = "insufficient_evidence"

    # Deterministic Situation Classification
    detected_risks: list[str] = []
    affected_services: list[str] = []
    relevant_classes: list[str] = []
    situation: SituationTypeLiteral = "normal_operation"
    severity: str = "info"

    if confidence == "insufficient_evidence":
        situation = "insufficient_evidence"
        severity = "critical"
        detected_risks.append("Required live telemetry sources unavailable or stale.")
    elif unready_workers:
        situation = "node_degradation"
        severity = "critical"
        detected_risks.append(f"Unready worker nodes detected: {', '.join(unready_workers)}")
    elif unready_pods or restarts_total >= 15:
        situation = "service_degradation"
        severity = "warning"
        affected_services.extend(unready_pods[:5] if unready_pods else ["gateway"])
        detected_risks.append(
            f"Pod readiness/restart anomaly: {len(unready_pods)} unready pods, "
            f"{restarts_total} container restarts."
        )
    elif max_cpu_pct is not None and max_cpu_pct >= policy.cpu_high_pct:
        situation = "cpu_contention"
        severity = "critical"
        detected_risks.append(
            f"Node CPU utilization {max_cpu_pct:.1f}% >= policy threshold {policy.cpu_high_pct}%."
        )
    elif max_mem_pct is not None and max_mem_pct >= policy.mem_high_pct:
        situation = "memory_pressure"
        severity = "critical"
        detected_risks.append(
            f"Node memory {max_mem_pct:.1f}% >= policy threshold {policy.mem_high_pct}%."
        )
    elif (
        checkout_p95_ms is not None
        and checkout_p95_ms >= checkout_sla_ms * policy.latency_sla_ratio
    ):
        situation = "checkout_pressure"
        severity = "critical"
        affected_services.extend(["gateway", "cart", "inventory", "pricing", "payment", "order"])
        relevant_classes.append("checkout")
        detected_risks.append(
            f"Checkout P95 latency {checkout_p95_ms:.1f}ms approaching/exceeding SLA "
            f"{checkout_sla_ms:.0f}ms."
        )
    elif scenario == "noisy_neighbour" or (
        max_s_ab is not None and max_s_ab >= policy.intf_high_threshold
    ):
        situation = "noisy_neighbour_interference"
        severity = "warning"
        affected_services.extend(["checkout", "cart", "background-workers"])
        relevant_classes.extend(["checkout", "background"])
        detected_risks.append(
            "Co-location interference exceeds policy threshold or noisy-neighbour scenario active."
        )
    elif scenario == "flash_sale":
        situation = "flash_sale_spike"
        severity = "warning"
        affected_services.extend(["gateway", "cart", "checkout", "catalog", "search"])
        relevant_classes.extend(["checkout", "cart", "browse"])
        detected_risks.append(
            "Flash-sale burst scenario requires proactive replica capacity check."
        )
    elif scenario == "high_priority_burst":
        situation = "checkout_pressure"
        severity = "warning"
        affected_services.extend(["gateway", "cart", "inventory", "pricing", "payment", "order"])
        relevant_classes.extend(["checkout", "cart", "login"])
        detected_risks.append("High-priority burst threatens checkout SLA headroom.")
    elif scenario == "gradual_drift" or (
        fc_checkout and (fc_checkout.peak_predicted_rps or 0.0) > 8.0
    ):
        situation = "forecasted_overload" if scenario == "gradual_drift" else "increasing_workload"
        severity = "warning"
        affected_services.extend(["gateway", "browse", "checkout"])
        relevant_classes.extend(["browse", "checkout"])
        detected_risks.append("Sustained demand drift detected toward capacity limits.")
    else:
        relevant_classes.extend(["login", "browse", "cart", "checkout", "background"])

    prov_final = DataProvenance.ACTUAL if cluster.reachable else (
        DataProvenance.SYNTHETIC if source == "synthetic_experiment" else DataProvenance.UNAVAILABLE
    )
    assessment = SituationAssessmentOut(
        situation_type=situation,
        severity=severity,  # type: ignore[arg-type]
        confidence_level=confidence,
        affected_services=sorted(set(affected_services)) or ["gateway", "checkout"],
        relevant_classes=relevant_classes or ["checkout", "browse", "cart", "login", "background"],
        detected_risks=detected_risks or ["No active SLA or contention violation detected."],
        evidence_reasons=evidence_reasons,
        data_provenance=prov_final,
        freshness_sec=freshness_sec,
        observations=observations,
    )

    return ObservationBundle(
        assessment=assessment,
        cluster=cluster,
        monitoring=monitoring,
        workloads=workloads,
        interference=interference,
        forecasts=forecasts,
    )
