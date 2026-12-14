"""Input integration from Kubernetes, Prometheus, Phase 5 Interference, and Phase 6 Forecasts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.forecasting.service import get_latest_class_forecasts
from app.interference.perf_resource import fit_service_perf_resource
from app.interference.resource_model import compute_sensitivities_from_matrix
from app.models.interference import InterferenceMatrixCellRecord
from app.monitoring.prometheus_client import PrometheusClient
from app.schemas.common import DataProvenance
from app.schemas.optimization import NodeCapacityInput, ServiceProfileInput
from app.services.service_catalog import MICROSERVICE_BLUEPRINTS

_SCENARIO_DEMAND_RPS: dict[str, dict[str, float]] = {
    "steady": {
        "login": 4.0,
        "browse": 12.0,
        "cart": 5.5,
        "checkout": 3.0,
        "background": 1.5,
    },
    "flash_sale": {
        "login": 10.0,
        "browse": 38.0,
        "cart": 18.0,
        "checkout": 12.0,
        "background": 2.0,
    },
    "noisy_neighbour": {
        "login": 6.0,
        "browse": 18.0,
        "cart": 9.0,
        "checkout": 6.5,
        "background": 8.0,
    },
    "high_priority_burst": {
        "login": 12.0,
        "browse": 14.0,
        "cart": 16.0,
        "checkout": 15.0,
        "background": 1.0,
    },
    "gradual_drift": {
        "login": 7.5,
        "browse": 24.0,
        "cart": 11.0,
        "checkout": 7.0,
        "background": 3.0,
    },
}

_BASE_SERVICE_LATENCY_MS: dict[str, float] = {
    "gateway": 6.0,
    "authentication": 12.0,
    "user": 10.0,
    "catalog": 14.0,
    "search": 18.0,
    "recommendation": 16.0,
    "cart": 12.0,
    "inventory": 15.0,
    "pricing": 11.0,
    "payment": 28.0,
    "shipping": 22.0,
    "order": 18.0,
    "notification": 9.0,
    "background-workers": 35.0,
}

_SYNTHETIC_DEFAULT_NODES: list[NodeCapacityInput] = [
    NodeCapacityInput(
        name="agenticsched-worker",
        role="worker",
        ready=True,
        schedulable=True,
        cpu_capacity_cores=4.0,
        memory_capacity_mb=4096.0,
        provenance=DataProvenance.SYNTHETIC,
    ),
    NodeCapacityInput(
        name="agenticsched-worker2",
        role="worker",
        ready=True,
        schedulable=True,
        cpu_capacity_cores=4.0,
        memory_capacity_mb=4096.0,
        provenance=DataProvenance.SYNTHETIC,
    ),
    NodeCapacityInput(
        name="agenticsched-worker3",
        role="worker",
        ready=True,
        schedulable=True,
        cpu_capacity_cores=4.0,
        memory_capacity_mb=4096.0,
        provenance=DataProvenance.SYNTHETIC,
    ),
]


def parse_k8s_cpu_cores(raw: str) -> float:
    text = str(raw).strip()
    if text.endswith("m"):
        return round(float(text[:-1]) / 1000.0, 4)
    return round(float(text), 4)


def parse_k8s_memory_mb(raw: str) -> float:
    text = str(raw).strip()
    m = re.match(r"^([0-9.]+)([a-zA-Z]*)$", text)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2)
    factors = {
        "": 1.0 / (1024 * 1024),
        "Ki": 1.0 / 1024.0,
        "Mi": 1.0,
        "Gi": 1024.0,
        "K": 1000.0 / (1024 * 1024),
        "M": 1e6 / (1024 * 1024),
        "G": 1e9 / (1024 * 1024),
    }
    return round(val * factors.get(unit, 1.0), 2)


def load_manifest_resources() -> dict[str, tuple[float, float]]:
    """Parse real configured container CPU/memory requests from infra/k8s."""
    manifest = (
        Path(__file__).resolve().parents[3] / "infra" / "k8s" / "ecommerce-services.yaml"
    )
    out: dict[str, tuple[float, float]] = {}
    if not manifest.exists():
        return out
    try:
        docs = list(yaml.safe_load_all(manifest.read_text(encoding="utf-8")))
        for doc in docs:
            if not doc or doc.get("kind") != "Deployment":
                continue
            name = doc["metadata"]["name"]
            res = doc["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]
            out[name] = (
                parse_k8s_cpu_cores(res.get("cpu", "40m")),
                parse_k8s_memory_mb(res.get("memory", "64Mi")),
            )
    except Exception:
        return out
    return out


@dataclass(slots=True)
class OptimizationProblemContext:
    """Self-contained mathematical optimization snapshot with provenance tracking."""

    nodes: list[NodeCapacityInput]
    services: list[ServiceProfileInput]
    current_placement: dict[str, dict[str, int]]  # service -> node -> count
    demand_rps: dict[str, float]  # chain_id -> rps
    interference_matrix: dict[tuple[str, str], float | None]  # (target, interferer) -> s_ab|None
    interference_measured_cells: int
    interference_total_cells: int
    data_source: str
    data_provenance: DataProvenance
    kubernetes_reachable: bool
    prometheus_reachable: bool
    warnings: list[str] = field(default_factory=list)


def _fetch_live_k8s_state() -> tuple[
    bool, list[NodeCapacityInput], dict[str, dict[str, int]]
]:
    settings = get_settings()
    try:
        cfg = client.Configuration()
        try:
            config.load_incluster_config(client_configuration=cfg)
        except ConfigException:
            config.load_kube_config(
                context=settings.kube_context or None,
                client_configuration=cfg,
            )
        cfg.retries = 0
        api = client.ApiClient(configuration=cfg)
        core_v1 = client.CoreV1Api(api)

        node_list = core_v1.list_node(_request_timeout=(0.5, 1.5))
        pod_list = core_v1.list_namespaced_pod(
            namespace=settings.kube_namespace,
            _request_timeout=(0.5, 1.5),
        )

        nodes: list[NodeCapacityInput] = []
        for n in node_list.items:
            labels = n.metadata.labels or {}
            role = "worker"
            for lk in labels:
                if lk.startswith("node-role.kubernetes.io/"):
                    role = lk.split("/", 1)[1] or "control-plane"
                    break
            taints = n.spec.taints if n.spec and n.spec.taints else []
            nosched = any(t.effect == "NoSchedule" for t in taints)
            ready = any(
                c.type == "Ready" and c.status == "True"
                for c in (n.status.conditions if n.status and n.status.conditions else [])
            )
            alloc = (n.status.allocatable or n.status.capacity) if n.status else {}
            cpu_c = parse_k8s_cpu_cores(alloc.get("cpu", "2"))
            mem_m = parse_k8s_memory_mb(alloc.get("memory", "2048Mi"))
            nodes.append(
                NodeCapacityInput(
                    name=n.metadata.name,
                    role=role,
                    ready=ready,
                    schedulable=(role != "control-plane" and not nosched and ready),
                    cpu_capacity_cores=max(0.1, cpu_c),
                    memory_capacity_mb=max(128.0, mem_m),
                    provenance=DataProvenance.ACTUAL,
                )
            )

        placement: dict[str, dict[str, int]] = {}
        for p in pod_list.items:
            node_name = p.spec.node_name if p.spec else None
            svc = (p.metadata.labels or {}).get("app")
            if node_name and svc:
                placement.setdefault(svc, {})[node_name] = (
                    placement.get(svc, {}).get(node_name, 0) + 1
                )

        return True, nodes, placement
    except Exception:
        return False, [], {}


def build_problem_context(
    db: Session,
    *,
    scenario: str = "flash_sale",
    source: str = "auto",
    demand_override: dict[str, float] | None = None,
    synthetic_node_scale: float = 1.0,
) -> OptimizationProblemContext:
    """Assemble live or synthetic cluster, interference, and forecast inputs cleanly."""
    settings = get_settings()
    prom_ok = PrometheusClient(settings.prometheus_url).is_ready()
    warnings: list[str] = []

    k8s_ok = False
    nodes: list[NodeCapacityInput] = []
    placement: dict[str, dict[str, int]] = {}

    if source in ("auto", "actual_cluster"):
        k8s_ok, nodes, placement = _fetch_live_k8s_state()

    if k8s_ok and nodes and source != "synthetic_experiment":
        data_source = "actual_cluster"
        provenance = DataProvenance.ACTUAL
    else:
        if source == "actual_cluster" and not k8s_ok:
            warnings.append(
                "Live Kubernetes cluster unreachable; falling back to synthetic cluster topology."
            )
        nodes = [
            n.model_copy(
                update={
                    "cpu_capacity_cores": round(n.cpu_capacity_cores * synthetic_node_scale, 3),
                    "memory_capacity_mb": round(n.memory_capacity_mb * synthetic_node_scale, 1),
                    "provenance": DataProvenance.SYNTHETIC,
                }
            )
            for n in _SYNTHETIC_DEFAULT_NODES
        ]
        data_source = "synthetic_experiment"
        provenance = DataProvenance.SYNTHETIC

    # Load Phase 5 Interference Matrix & Sensitivities
    matrix_rows = db.scalars(select(InterferenceMatrixCellRecord)).all()
    matrix_map: dict[tuple[str, str], float | None] = {}
    measured_cells = 0
    for cell in matrix_rows:
        eff = cell.online_s_ab if cell.online_s_ab is not None else cell.offline_s_ab
        matrix_map[(cell.target_service, cell.interferer)] = eff
        if eff is not None:
            measured_cells += 1
    if measured_cells == 0:
        warnings.append(
            "No Phase 5 empirical interference matrix measurements persisted yet; "
            "resource-aware sensitivity estimates used for J_intf."
        )

    sens_list = compute_sensitivities_from_matrix(db)
    sens_map = {s.service: s for s in sens_list}
    manifest_res = load_manifest_resources()

    # Phase 6 Forecasts (when source uses actual data and scenario == 'steady'/'auto')
    latest_fc = get_latest_class_forecasts(db)
    fc_map = {f.request_class: f for f in latest_fc}
    demand = dict(_SCENARIO_DEMAND_RPS.get(scenario, _SCENARIO_DEMAND_RPS["steady"]))
    if source == "actual_cluster" and scenario == "steady" and fc_map:
        for cls_name, fc in fc_map.items():
            if fc.peak_predicted_rps is not None and fc.data_provenance == DataProvenance.ACTUAL:
                demand[cls_name] = max(0.5, fc.peak_predicted_rps)
    elif source == "auto" and fc_map and scenario != "flash_sale":
        # Keep scenario explicit, note provenance if forecasts are synthetic
        if any(f.data_provenance == DataProvenance.SYNTHETIC for f in fc_map.values()):
            warnings.append(
                "Latest Phase 6 forecasts are synthetic; using selected scenario profile."
            )

    if demand_override:
        for k, v in demand_override.items():
            if k in demand:
                demand[k] = max(0.0, float(v))

    services: list[ServiceProfileInput] = []
    avail_workers = [n.name for n in nodes if n.schedulable]

    for idx, bp in enumerate(MICROSERVICE_BLUEPRINTS):
        cpu_req, mem_req = manifest_res.get(bp.id, (0.04, 64.0))
        pr_fit = fit_service_perf_resource(db, bp.id)
        suitable = bool(pr_fit.suitable)
        base_lat = _BASE_SERVICE_LATENCY_MS.get(bp.id, 14.0)
        # Single-replica sustainable RPS capacity (scaled cleanly with cpu_req)
        rep_cap = 22.0 if bp.id == "gateway" else (16.0 if bp.criticality == "critical" else 14.0)
        if suitable and pr_fit.alpha_f and pr_fit.alpha_f > 0:
            rep_cap = max(5.0, round(pr_fit.alpha_f * cpu_req, 2))

        chain_sens_key = (
            "checkout"
            if "checkout" in bp.chains
            else (
                "cart"
                if "cart" in bp.chains
                else ("login" if "login" in bp.chains else "browse")
            )
        )
        sens = sens_map.get(chain_sens_key)

        services.append(
            ServiceProfileInput(
                service=bp.id,
                criticality=bp.criticality,
                cpu_request_cores=cpu_req,
                memory_request_mb=mem_req,
                cpu_per_rps_cores=0.004 if bp.id == "gateway" else 0.005,
                replica_capacity_rps=rep_cap,
                base_latency_ms=base_lat,
                min_replicas=1,
                max_replicas=6 if bp.criticality == "critical" else 4,
                perf_resource_suitable=suitable,
                cpu_sensitivity=sens.cpu_sensitivity if sens else 0.5,
                memory_sensitivity=sens.memory_sensitivity if sens else 0.35,
            )
        )

        # Ensure initial placement map has default worker entries if synthetic/empty
        if bp.id not in placement and avail_workers:
            default_node = avail_workers[idx % len(avail_workers)]
            placement[bp.id] = {default_node: 1}

    return OptimizationProblemContext(
        nodes=nodes,
        services=services,
        current_placement=placement,
        demand_rps=demand,
        interference_matrix=matrix_map,
        interference_measured_cells=measured_cells,
        interference_total_cells=max(24, len(matrix_rows)),
        data_source=data_source,
        data_provenance=provenance,
        kubernetes_reachable=k8s_ok,
        prometheus_reachable=prom_ok,
        warnings=warnings,
    )
