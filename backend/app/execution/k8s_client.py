"""Narrowly-scoped Kubernetes Python client for allowlisted Deployment scaling & inspection."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException

from app.core.config import get_settings


@dataclass(slots=True)
class DeploymentLiveState:
    """Live Kubernetes Deployment state and resource requests."""

    namespace: str
    name: str
    desired_replicas: int
    available_replicas: int
    ready_replicas: int
    generation: int
    observed_generation: int
    revision: str
    resource_version: str
    cpu_request_cores_per_pod: float
    mem_request_mib_per_pod: float
    pod_restarts: int = 0
    pods_ready: int = 0
    pods_total: int = 0


@dataclass(slots=True)
class ClusterCapacityState:
    """Live Kubernetes node allocatable capacity & namespace ResourceQuota summary."""

    reachable: bool
    allocatable_cpu_cores: float
    allocatable_mem_mib: float
    requested_cpu_cores: float
    requested_mem_mib: float
    quota_hard_pods: int | None = None
    quota_used_pods: int | None = None
    error: str | None = None


@dataclass(slots=True)
class RolloutHistoryItem:
    """ReplicaSet revision entry for rollout history inspection."""

    revision: str
    replicaset_name: str
    replicas: int
    ready_replicas: int


@dataclass(slots=True)
class ScaleOperationResult:
    """Confirmed result of a Kubernetes Deployment scale/rollback call."""

    success: bool
    namespace: str
    deployment: str
    previous_replicas: int
    target_replicas: int
    resource_version: str | None
    rollout_confirmed: bool
    live_state: DeploymentLiveState | None = None
    k8s_response: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None


def _parse_cpu_cores(raw: str | None) -> float:
    if not raw:
        return 0.1
    val = str(raw).strip()
    if val.endswith("m"):
        return float(val[:-1]) / 1000.0
    return float(val)


def _parse_mem_mib(raw: str | None) -> float:
    if not raw:
        return 128.0
    val = str(raw).strip()
    if val.endswith("Mi"):
        return float(val[:-2])
    if val.endswith("Gi"):
        return float(val[:-2]) * 1024.0
    if val.endswith("Ki"):
        return float(val[:-2]) / 1024.0
    return float(val) / (1024.0 * 1024.0)


class KubernetesExecutionClient:
    """Official kubernetes-client wrapper restricted to Deployment inspection, scale & rollback."""

    def _build_clients(self) -> tuple[client.AppsV1Api, client.CoreV1Api]:
        settings = get_settings()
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
        return client.AppsV1Api(api_client=api_client), client.CoreV1Api(api_client=api_client)

    def get_cluster_capacity(self, namespace: str) -> ClusterCapacityState:
        try:
            _, core_v1 = self._build_clients()
            nodes = core_v1.list_node(_request_timeout=(1.0, 2.0)).items
            pods = core_v1.list_namespaced_pod(
                namespace=namespace, _request_timeout=(1.0, 2.0)
            ).items
            quotas = core_v1.list_namespaced_resource_quota(
                namespace=namespace, _request_timeout=(1.0, 2.0)
            ).items

            alloc_cpu = sum(
                _parse_cpu_cores((n.status.allocatable or {}).get("cpu"))
                for n in nodes
                if n.status and n.status.allocatable
            )
            alloc_mem = sum(
                _parse_mem_mib((n.status.allocatable or {}).get("memory"))
                for n in nodes
                if n.status and n.status.allocatable
            )

            req_cpu = 0.0
            req_mem = 0.0
            for p in pods:
                for c in (p.spec.containers if p.spec else []):
                    reqs = (c.resources.requests if c.resources and c.resources.requests else {})
                    req_cpu += _parse_cpu_cores(reqs.get("cpu"))
                    req_mem += _parse_mem_mib(reqs.get("memory"))

            q_hard = None
            q_used = None
            if quotas:
                hard = quotas[0].status.hard or {} if quotas[0].status else {}
                used = quotas[0].status.used or {} if quotas[0].status else {}
                if "pods" in hard:
                    q_hard = int(hard["pods"])
                if "pods" in used:
                    q_used = int(used["pods"])

            return ClusterCapacityState(
                reachable=True,
                allocatable_cpu_cores=round(alloc_cpu, 3),
                allocatable_mem_mib=round(alloc_mem, 1),
                requested_cpu_cores=round(req_cpu, 3),
                requested_mem_mib=round(req_mem, 1),
                quota_hard_pods=q_hard,
                quota_used_pods=q_used,
            )
        except Exception as exc:
            return ClusterCapacityState(
                reachable=False,
                allocatable_cpu_cores=0.0,
                allocatable_mem_mib=0.0,
                requested_cpu_cores=0.0,
                requested_mem_mib=0.0,
                error=str(exc),
            )

    def get_deployment_state(self, namespace: str, name: str) -> DeploymentLiveState:
        apps_v1, core_v1 = self._build_clients()
        dep = apps_v1.read_namespaced_deployment(
            name=name, namespace=namespace, _request_timeout=(1.0, 3.0)
        )
        pods = core_v1.list_namespaced_pod(
            namespace=namespace,
            label_selector=f"app={name}",
            _request_timeout=(1.0, 3.0),
        ).items

        cpu_per_pod = 0.05
        mem_per_pod = 64.0
        containers = (
            dep.spec.template.spec.containers if dep.spec and dep.spec.template.spec else []
        )
        if containers:
            reqs = containers[0].resources.requests if containers[0].resources else None
            if reqs:
                cpu_per_pod = _parse_cpu_cores(reqs.get("cpu"))
                mem_per_pod = _parse_mem_mib(reqs.get("memory"))

        restarts = 0
        ready_pods = 0
        for p in pods:
            statuses = p.status.container_statuses if p.status else None
            if statuses:
                restarts += sum(int(s.restart_count or 0) for s in statuses)
                if all(bool(s.ready) for s in statuses):
                    ready_pods += 1

        ann = dep.metadata.annotations or {}
        return DeploymentLiveState(
            namespace=namespace,
            name=name,
            desired_replicas=int(dep.spec.replicas or 0),
            available_replicas=int((dep.status.available_replicas or 0) if dep.status else 0),
            ready_replicas=int((dep.status.ready_replicas or 0) if dep.status else 0),
            generation=int(dep.metadata.generation or 1),
            observed_generation=int((dep.status.observed_generation or 0) if dep.status else 0),
            revision=str(ann.get("deployment.kubernetes.io/revision", "1")),
            resource_version=str(dep.metadata.resource_version or ""),
            cpu_request_cores_per_pod=cpu_per_pod,
            mem_request_mib_per_pod=mem_per_pod,
            pod_restarts=restarts,
            pods_ready=ready_pods,
            pods_total=len(pods),
        )

    def get_rollout_history(self, namespace: str, name: str) -> list[RolloutHistoryItem]:
        apps_v1, _ = self._build_clients()
        rss = apps_v1.list_namespaced_replica_set(
            namespace=namespace,
            label_selector=f"app={name}",
            _request_timeout=(1.0, 3.0),
        ).items
        items: list[RolloutHistoryItem] = []
        for rs in rss:
            ann = rs.metadata.annotations or {}
            rev = str(ann.get("deployment.kubernetes.io/revision", "0"))
            items.append(
                RolloutHistoryItem(
                    revision=rev,
                    replicaset_name=rs.metadata.name,
                    replicas=int(rs.spec.replicas or 0),
                    ready_replicas=int((rs.status.ready_replicas or 0) if rs.status else 0),
                )
            )
        return sorted(items, key=lambda r: int(r.revision) if r.revision.isdigit() else 0)

    def scale_deployment(
        self,
        *,
        namespace: str,
        name: str,
        target_replicas: int,
        expected_resource_version: str | None = None,
        rollout_timeout_sec: int = 45,
    ) -> ScaleOperationResult:
        """Scale an allowlisted Deployment with optimistic concurrency & rollout verification."""
        try:
            before = self.get_deployment_state(namespace, name)
            if (
                expected_resource_version
                and before.resource_version
                and before.resource_version != expected_resource_version
            ):
                return ScaleOperationResult(
                    success=False,
                    namespace=namespace,
                    deployment=name,
                    previous_replicas=before.desired_replicas,
                    target_replicas=target_replicas,
                    resource_version=before.resource_version,
                    rollout_confirmed=False,
                    live_state=before,
                    error_message=(
                        f"Stale resourceVersion: expected {expected_resource_version}, "
                        f"live is {before.resource_version}."
                    ),
                )

            apps_v1, _ = self._build_clients()
            patched = apps_v1.patch_namespaced_deployment_scale(
                name=name,
                namespace=namespace,
                body={"spec": {"replicas": int(target_replicas)}},
                _request_timeout=(2.0, 5.0),
            )
            new_rv = str(patched.metadata.resource_version or "")

            deadline = time.monotonic() + max(5, rollout_timeout_sec)
            confirmed_state: DeploymentLiveState | None = None
            confirmed = False
            while time.monotonic() <= deadline:
                st = self.get_deployment_state(namespace, name)
                confirmed_state = st
                if (
                    st.desired_replicas == target_replicas
                    and st.observed_generation >= st.generation
                    and st.available_replicas == target_replicas
                    and st.ready_replicas == target_replicas
                ):
                    confirmed = True
                    break
                time.sleep(0.5)

            return ScaleOperationResult(
                success=confirmed,
                namespace=namespace,
                deployment=name,
                previous_replicas=before.desired_replicas,
                target_replicas=target_replicas,
                resource_version=new_rv,
                rollout_confirmed=confirmed,
                live_state=confirmed_state,
                k8s_response={
                    "patched_replicas": target_replicas,
                    "resource_version": new_rv,
                    "observed_generation": (
                        confirmed_state.observed_generation if confirmed_state else None
                    ),
                    "available_replicas": (
                        confirmed_state.available_replicas if confirmed_state else None
                    ),
                },
                error_message=(
                    None
                    if confirmed
                    else f"Rollout confirmation timed out after {rollout_timeout_sec}s."
                ),
            )
        except Exception as exc:
            return ScaleOperationResult(
                success=False,
                namespace=namespace,
                deployment=name,
                previous_replicas=0,
                target_replicas=target_replicas,
                resource_version=None,
                rollout_confirmed=False,
                error_message=str(exc),
            )


default_k8s_client = KubernetesExecutionClient()
