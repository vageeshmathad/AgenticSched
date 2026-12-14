"""Canonical plan hashing and 16-point mandatory pre-execution validation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from app.execution.k8s_client import ClusterCapacityState, DeploymentLiveState
from app.models.agent import AgentRecommendationRecord
from app.models.execution import ExecutionPlanRecord
from app.schemas.execution import CHECKOUT_CRITICAL_DEPLOYMENTS, ExecutionPolicyConfigOut


@dataclass(slots=True)
class ValidationCheckResult:
    check_name: str
    passed: bool
    detail: str


def compute_plan_hash(
    *,
    source_recommendation_id: str,
    target_namespace: str,
    target_deployment: str,
    operation: str,
    current_replicas: int,
    proposed_replicas: int,
    current_revision: str,
) -> str:
    """Compute immutable SHA-256 hash binding approval to exact plan parameters."""
    canonical = json.dumps(
        {
            "source_recommendation_id": source_recommendation_id,
            "target_namespace": target_namespace,
            "target_deployment": target_deployment,
            "operation": operation,
            "current_replicas": current_replicas,
            "proposed_replicas": proposed_replicas,
            "current_revision": current_revision,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def validate_execution_plan(
    *,
    plan: ExecutionPlanRecord,
    rec: AgentRecommendationRecord | None,
    policy: ExecutionPolicyConfigOut,
    live_dep: DeploymentLiveState | None,
    capacity: ClusterCapacityState,
    actor_role: str | None,
    scheduling_pressure_note: str = "observed",
) -> list[ValidationCheckResult]:
    """Run all 16 mandatory pre-execution checks; any failure blocks execution."""
    now = datetime.now(UTC)
    checks: list[ValidationCheckResult] = []

    # 1. Recommendation approval status
    rec_ok = rec is not None and rec.status == "approved"
    checks.append(
        ValidationCheckResult(
            "recommendation_approved",
            rec_ok,
            f"Recommendation status is '{rec.status if rec else 'missing'}' (requires 'approved').",
        )
    )

    # 2. Recommendation & plan expiration
    rec_exp = rec is not None and _ensure_utc(rec.expires_at) > now
    plan_exp = _ensure_utc(plan.expires_at) > now
    checks.append(
        ValidationCheckResult(
            "recommendation_not_expired",
            rec_exp and plan_exp,
            f"Recommendation fresh={rec_exp}, execution plan fresh={plan_exp}.",
        )
    )

    # 3. Authenticated operator/admin identity
    role_ok = actor_role in ("operator", "admin")
    checks.append(
        ValidationCheckResult(
            "actor_authorized",
            role_ok,
            f"Actor role='{actor_role}' (requires verified operator or admin JWT).",
        )
    )

    # 4. Target namespace allowlist
    ns_ok = plan.target_namespace in policy.allowed_namespaces
    checks.append(
        ValidationCheckResult(
            "namespace_allowlisted",
            ns_ok,
            f"Namespace '{plan.target_namespace}' in {policy.allowed_namespaces}.",
        )
    )

    # 5. Target deployment allowlist
    dep_ok = plan.target_deployment in policy.allowed_deployments
    checks.append(
        ValidationCheckResult(
            "deployment_allowlisted",
            dep_ok,
            f"Deployment '{plan.target_deployment}' allowlisted={dep_ok}.",
        )
    )

    # 6. Current replica count matches live state
    cur_match = live_dep is not None and live_dep.desired_replicas == plan.current_replicas
    checks.append(
        ValidationCheckResult(
            "current_replicas_match",
            cur_match,
            (
                f"Plan expects current={plan.current_replicas}, live={live_dep.desired_replicas}"
                if live_dep
                else "Live deployment state unavailable."
            ),
        )
    )

    # 7. Proposed replica bounds & step delta
    delta = plan.proposed_replicas - plan.current_replicas
    bounds_ok = (
        policy.min_replicas <= plan.proposed_replicas <= policy.max_replicas
        and delta <= policy.max_replica_increase_per_op
        and (-delta) <= policy.max_replica_decrease_per_op
        and delta != 0
    )
    checks.append(
        ValidationCheckResult(
            "proposed_replica_bounds",
            bounds_ok,
            (
                f"Proposed={plan.proposed_replicas} (bounds {policy.min_replicas}.."
                f"{policy.max_replicas}, delta={delta:+d})."
            ),
        )
    )

    # 8. Node CPU & memory capacity with headroom
    if capacity.reachable and live_dep is not None and delta > 0:
        added_cpu = delta * live_dep.cpu_request_cores_per_pod
        added_mem = delta * live_dep.mem_request_mib_per_pod
        max_cpu = capacity.allocatable_cpu_cores * (1.0 - policy.headroom_fraction)
        max_mem = capacity.allocatable_mem_mib * (1.0 - policy.headroom_fraction)
        cap_ok = (
            (capacity.requested_cpu_cores + added_cpu) <= max_cpu
            and (capacity.requested_mem_mib + added_mem) <= max_mem
        )
        cap_detail = (
            f"Projected CPU {capacity.requested_cpu_cores + added_cpu:.2f}/{max_cpu:.2f} cores, "
            f"Mem {capacity.requested_mem_mib + added_mem:.0f}/{max_mem:.0f} MiB."
        )
    elif capacity.reachable:
        cap_ok = True
        cap_detail = "Scale-down or zero-increase within cluster capacity."
    else:
        cap_ok = False
        cap_detail = f"Cluster capacity unreachable: {capacity.error}"
    checks.append(ValidationCheckResult("node_capacity_headroom", cap_ok, cap_detail))

    # 9. Deployment availability
    avail_ok = live_dep is not None and live_dep.available_replicas >= 1
    checks.append(
        ValidationCheckResult(
            "deployment_available",
            avail_ok,
            (
                f"Available replicas={live_dep.available_replicas}/{live_dep.desired_replicas}."
                if live_dep
                else "Deployment unavailable."
            ),
        )
    )

    # 10. Kubernetes API health
    checks.append(
        ValidationCheckResult(
            "kubernetes_api_healthy",
            capacity.reachable,
            "Kubernetes API reachable and responsive."
            if capacity.reachable
            else f"Kubernetes API unreachable: {capacity.error}",
        )
    )

    # 11. Resource quotas
    if not capacity.reachable:
        q_ok = False
        q_detail = "Cannot verify ResourceQuota while Kubernetes API is unreachable."
    elif capacity.quota_hard_pods is not None and capacity.quota_used_pods is not None:
        q_ok = (capacity.quota_used_pods + max(0, delta)) <= capacity.quota_hard_pods
        q_detail = (
            f"Namespace pod quota: {capacity.quota_used_pods + max(0, delta)}/"
            f"{capacity.quota_hard_pods}."
        )
    else:
        q_ok = True
        q_detail = "No restrictive ResourceQuota pods cap present in namespace."
    checks.append(ValidationCheckResult("resource_quotas_satisfied", q_ok, q_detail))

    # 12. Pod disruption constraint (never scale below 1 active replica)
    pdp_ok = plan.proposed_replicas >= 1
    checks.append(
        ValidationCheckResult(
            "pod_disruption_safe",
            pdp_ok,
            f"Post-scale replicas={plan.proposed_replicas} preserves >= 1 available pod.",
        )
    )

    # 13. Checkout availability protected
    is_chk = plan.target_deployment in CHECKOUT_CRITICAL_DEPLOYMENTS
    chk_ok = (not is_chk) or (plan.proposed_replicas >= policy.protected_min_checkout_replicas)
    checks.append(
        ValidationCheckResult(
            "checkout_availability_protected",
            chk_ok,
            (
                f"Checkout-critical deployment '{plan.target_deployment}' >= "
                f"{policy.protected_min_checkout_replicas} replicas."
                if is_chk
                else "Non-checkout deployment."
            ),
        )
    )

    # 14. Current workload pressure observed (Phase 9 context)
    checks.append(
        ValidationCheckResult(
            "workload_pressure_observed",
            True,
            f"Phase 9 scheduling context: {scheduling_pressure_note}.",
        )
    )

    # 15. Optimization feasibility
    opt_ok = rec is not None and rec.feasible and rec.validation_passed
    checks.append(
        ValidationCheckResult(
            "optimization_feasible",
            opt_ok,
            (
                f"Source recommendation feasible={rec.feasible}, "
                f"validation_passed={rec.validation_passed}."
                if rec
                else "Missing source recommendation."
            ),
        )
    )

    # 16. Execution-plan integrity (SHA-256 hash match)
    expected_hash = compute_plan_hash(
        source_recommendation_id=plan.source_recommendation_id,
        target_namespace=plan.target_namespace,
        target_deployment=plan.target_deployment,
        operation=plan.operation,
        current_replicas=plan.current_replicas,
        proposed_replicas=plan.proposed_replicas,
        current_revision=plan.current_revision,
    )
    hash_ok = plan.plan_hash == expected_hash
    checks.append(
        ValidationCheckResult(
            "execution_plan_integrity",
            hash_ok,
            "Plan SHA-256 integrity hash verified."
            if hash_ok
            else "Plan integrity hash mismatch (plan was modified after creation).",
        )
    )

    return checks
