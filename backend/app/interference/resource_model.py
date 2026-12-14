"""Resource-aware interference model I_i and empirical sensitivity estimation."""

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.interference import InterferenceMatrixCellRecord
from app.monitoring.collector import collect_monitoring_snapshot
from app.schemas.common import DataProvenance
from app.schemas.interference import (
    NodeContentionOut,
    ResourceAwareModelResponse,
    ResourceSensitivityOut,
    ServiceInterferenceEstimateOut,
)

# Map stressor workloads to their dominant resource vector k
STRESSOR_RESOURCE_MAP = {
    "cpu_intensive": "cpu",
    "memory_intensive": "memory",
    "io_intensive": "io",
    "network_intensive": "network",
}

DEFAULT_SENSITIVITIES: dict[str, dict[str, float]] = {
    "checkout": {"cpu": 0.65, "memory": 0.45, "io": 0.35, "network": 0.55},
    "cart": {"cpu": 0.45, "memory": 0.40, "io": 0.30, "network": 0.40},
    "browse": {"cpu": 0.50, "memory": 0.35, "io": 0.25, "network": 0.45},
    "login": {"cpu": 0.55, "memory": 0.25, "io": 0.15, "network": 0.35},
}


def compute_sensitivities_from_matrix(db: Session) -> list[ResourceSensitivityOut]:
    """Derive sigma_i^k from measured matrix cells, falling back to priors if unmeasured."""
    cells = db.scalars(select(InterferenceMatrixCellRecord)).all()
    by_svc: dict[str, dict[str, float]] = {}
    for cell in cells:
        eff = cell.online_s_ab if cell.online_s_ab is not None else cell.offline_s_ab
        res_k = STRESSOR_RESOURCE_MAP.get(cell.interferer)
        if eff is not None and res_k:
            by_svc.setdefault(cell.target_service, {})[res_k] = max(0.05, round(abs(eff), 3))

    services = sorted(set(DEFAULT_SENSITIVITIES.keys()) | set(by_svc.keys()))
    out: list[ResourceSensitivityOut] = []
    for svc in services:
        defaults = DEFAULT_SENSITIVITIES.get(
            svc, {"cpu": 0.5, "memory": 0.35, "io": 0.25, "network": 0.4}
        )
        measured = by_svc.get(svc, {})
        has_measured = len(measured) > 0
        out.append(
            ResourceSensitivityOut(
                service=svc,
                cpu_sensitivity=measured.get("cpu", defaults["cpu"]),
                memory_sensitivity=measured.get("memory", defaults["memory"]),
                io_sensitivity=measured.get("io", defaults["io"]),
                network_sensitivity=measured.get("network", defaults["network"]),
                provenance=DataProvenance.ACTUAL if has_measured else DataProvenance.SIMULATED,
            )
        )
    return out


def evaluate_resource_aware_model(db: Session, window: str = "5m") -> ResourceAwareModelResponse:
    """Compute I_i = sum_j x_ij * sum_k sigma_i^k * (sum_{m != i} x_mj * u_m^k) / R_j^k."""
    sensitivities = compute_sensitivities_from_matrix(db)
    sens_map = {s.service: s for s in sensitivities}

    mon = collect_monitoring_snapshot(db, window=window)  # type: ignore[arg-type]
    node_map = {n.node: n for n in mon.nodes}

    # Group live pods by node
    pods_by_node: dict[str, list] = {}
    for p in mon.pods:
        if p.node:
            pods_by_node.setdefault(p.node, []).append(p)

    # Observed matrix values for validation comparison
    cells = db.scalars(select(InterferenceMatrixCellRecord)).all()
    obs_by_target: dict[str, float] = {}
    for cell in cells:
        eff = cell.online_s_ab if cell.online_s_ab is not None else cell.offline_s_ab
        if eff is not None:
            obs_by_target[cell.target_service] = max(
                obs_by_target.get(cell.target_service, 0.0), eff
            )

    service_estimates: list[ServiceInterferenceEstimateOut] = []
    node_contention: list[NodeContentionOut] = []

    for node_name, node_pods in sorted(pods_by_node.items()):
        n_metric = node_map.get(node_name)
        # Node resource capacities R_j^k
        r_cpu = 12.0  # Kind Docker node logical cores; normalized fallback
        r_mem_mb = n_metric.memory_total_mb if (n_metric and n_metric.memory_total_mb) else 16000.0
        r_net_bps = 10_000_000.0  # 10 MB/s nominal virtual NIC baseline
        r_io_bps = 50_000_000.0   # 50 MB/s nominal virtual block baseline

        svc_names_on_node: list[str] = []
        node_scores: list[float] = []

        for pod in node_pods:
            svc = pod.service
            svc_names_on_node.append(svc)
            if svc not in sens_map:
                continue

            sig = sens_map[svc]
            # Sum neighbour usage u_m^k for all m != i on node j
            neigh_cpu = sum(
                (m.cpu_cores or 0.0) for m in node_pods if m.pod != pod.pod
            )
            neigh_mem = sum(
                (m.memory_mb or 0.0) for m in node_pods if m.pod != pod.pod
            )
            neigh_net = sum(
                ((m.network_rx_bps or 0.0) + (m.network_tx_bps or 0.0))
                for m in node_pods
                if m.pod != pod.pod
            )
            neigh_io = sum(
                ((m.fs_read_bps or 0.0) + (m.fs_write_bps or 0.0))
                for m in node_pods
                if m.pod != pod.pod
            )

            i_val = (
                sig.cpu_sensitivity * (neigh_cpu / r_cpu)
                + sig.memory_sensitivity * (neigh_mem / r_mem_mb)
                + sig.network_sensitivity * (neigh_net / r_net_bps)
                + sig.io_sensitivity * (neigh_io / r_io_bps)
            )
            i_val = round(i_val, 4)
            node_scores.append(i_val)

            obs = obs_by_target.get(svc)
            abs_err = round(abs(i_val - obs), 4) if obs is not None else None
            service_estimates.append(
                ServiceInterferenceEstimateOut(
                    service=svc,
                    node=node_name,
                    predicted_i=i_val,
                    observed_s_ab=round(obs, 4) if obs is not None else None,
                    absolute_error=abs_err,
                    provenance=(
                        DataProvenance.ACTUAL
                        if mon.provenance == DataProvenance.ACTUAL
                        else DataProvenance.UNAVAILABLE
                    ),
                )
            )

        node_contention.append(
            NodeContentionOut(
                node=node_name,
                services_placed=sorted(set(svc_names_on_node)),
                cpu_utilization_pct=n_metric.cpu_percent if n_metric else None,
                memory_utilization_pct=n_metric.memory_percent if n_metric else None,
                predicted_interference_score=round(sum(node_scores), 4),
                provenance=mon.provenance,
            )
        )

    errors = [e.absolute_error for e in service_estimates if e.absolute_error is not None]
    mae = round(sum(errors) / len(errors), 4) if errors else None
    rmse = (
        round(math.sqrt(sum(err**2 for err in errors) / len(errors)), 4) if errors else None
    )

    return ResourceAwareModelResponse(
        sensitivities=sensitivities,
        node_contention=node_contention,
        service_estimates=service_estimates,
        mae=mae,
        rmse=rmse,
        provenance=mon.provenance,
    )
