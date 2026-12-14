"""Kubernetes cluster connectivity probing service."""

import time
from datetime import UTC, datetime

from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException

from app.core.config import get_settings
from app.core.logging import get_logger
from app.schemas.common import (
    ClusterNodeOut,
    ClusterOverviewResponse,
    ClusterPodOut,
    DataProvenance,
)

logger = get_logger("app.services.cluster")

_CACHE_TTL_SEC = 5.0
_cached_probe: tuple[float, ClusterOverviewResponse] | None = None


def _extract_node_role(labels: dict[str, str] | None) -> str:
    if not labels:
        return "worker"
    for key in labels:
        if key.startswith("node-role.kubernetes.io/"):
            role = key.split("/", 1)[1]
            return role or "control-plane"
    return "worker"


def _is_node_ready(conditions: list | None) -> bool:
    if not conditions:
        return False
    return any(c.type == "Ready" and c.status == "True" for c in conditions)


def _is_pod_ready(statuses: list | None) -> bool:
    if not statuses:
        return False
    return all(bool(cs.ready) for cs in statuses)


def probe_cluster(force: bool = False) -> ClusterOverviewResponse:
    """Probe the configured Kubernetes context without mocking cluster state."""
    global _cached_probe
    now_mono = time.monotonic()
    if (
        not force
        and _cached_probe is not None
        and (now_mono - _cached_probe[0]) < _CACHE_TTL_SEC
    ):
        return _cached_probe[1]

    settings = get_settings()
    checked_at = datetime.now(UTC)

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
        api_client = client.ApiClient(configuration=cfg)
        core_v1 = client.CoreV1Api(api_client=api_client)
        node_list = core_v1.list_node(_request_timeout=(0.5, 1.5))
        pod_list = core_v1.list_namespaced_pod(
            namespace=settings.kube_namespace,
            _request_timeout=(0.5, 1.5),
        )

        nodes = [
            ClusterNodeOut(
                name=n.metadata.name,
                role=_extract_node_role(n.metadata.labels),
                ready=_is_node_ready(n.status.conditions if n.status else None),
                kubelet_version=(
                    n.status.node_info.kubelet_version
                    if n.status and n.status.node_info
                    else "unknown"
                ),
                os_image=(
                    n.status.node_info.os_image
                    if n.status and n.status.node_info
                    else "unknown"
                ),
                cpu_capacity=(
                    str(n.status.capacity.get("cpu", "0"))
                    if n.status and n.status.capacity
                    else "0"
                ),
                memory_capacity=(
                    str(n.status.capacity.get("memory", "0"))
                    if n.status and n.status.capacity
                    else "0"
                ),
            )
            for n in node_list.items
        ]

        pods = [
            ClusterPodOut(
                name=p.metadata.name,
                namespace=p.metadata.namespace or settings.kube_namespace,
                node_name=p.spec.node_name if p.spec else None,
                phase=(p.status.phase if p.status and p.status.phase else "Unknown"),
                ready=_is_pod_ready(p.status.container_statuses if p.status else None),
            )
            for p in pod_list.items
        ]

        result = ClusterOverviewResponse(
            reachable=True,
            context=settings.kube_context,
            namespace=settings.kube_namespace,
            cluster_status="connected",
            message=f"Connected to Kubernetes context '{settings.kube_context}'.",
            node_count=len(nodes),
            pod_count=len(pods),
            nodes=nodes,
            pods=pods,
            checked_at=checked_at,
            provenance=DataProvenance.ACTUAL,
        )
        _cached_probe = (time.monotonic(), result)
        return result
    except Exception as exc:
        logger.info("Kubernetes cluster probe unreachable", extra={"reason": str(exc)})
        result = ClusterOverviewResponse(
            reachable=False,
            context=settings.kube_context,
            namespace=settings.kube_namespace,
            cluster_status="unreachable",
            message=(
                f"Kubernetes cluster '{settings.kube_context}' is currently unreachable "
                f"({type(exc).__name__}). Start Docker Desktop / Kind in Phase 2 to connect."
            ),
            node_count=0,
            pod_count=0,
            nodes=[],
            pods=[],
            checked_at=checked_at,
            provenance=DataProvenance.UNAVAILABLE,
        )
        _cached_probe = (time.monotonic(), result)
        return result
