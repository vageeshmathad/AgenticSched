"""Exact mathematical evaluator, DAG chain latency model, and constraint verifier."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.optimization.context import OptimizationProblemContext
from app.schemas.optimization import (
    NodeAllocationOut,
    ObjectiveValuesOut,
    OptimizationSolutionOut,
    ServiceAllocationOut,
)
from app.services.service_catalog import SERVICE_CHAIN_BLUEPRINTS

_CHAIN_PRIORITY = {"checkout": 3.0, "login": 1.5, "cart": 1.5, "browse": 1.0, "background": 0.0}
_SVC_CHAIN_KEY: dict[str, list[str]] = {
    "gateway": ["login", "browse", "cart", "checkout"],
    "authentication": ["login", "cart"],
    "user": ["login"],
    "catalog": ["browse"],
    "search": ["browse"],
    "recommendation": ["browse"],
    "cart": ["cart", "checkout"],
    "inventory": ["checkout"],
    "pricing": ["checkout"],
    "payment": ["checkout"],
    "shipping": ["checkout"],
    "order": ["checkout"],
    "notification": ["checkout"],
    "background-workers": ["background"],
}


@dataclass(slots=True)
class EvaluationResult:
    """Internal numeric evaluation of an integer placement matrix Y (S x N)."""

    feasible: bool
    g_constraints: list[float]  # <= 0 indicates constraint satisfaction
    violations: list[str]
    objectives: tuple[float, float, float, float, float]  # J_SLA, J_intf, J_bal, J_cost, J_mig
    checkout_latency_ms: float
    sla_violation_rate: float
    chain_latencies_ms: dict[str, float]
    total_replicas: int
    total_migrations: int
    interference_coverage_pct: float
    unmeasured_pairs_count: int
    node_allocations: list[NodeAllocationOut]
    service_allocations: list[ServiceAllocationOut]


def compute_service_demands(ctx: OptimizationProblemContext) -> dict[str, float]:
    """Sum predicted RPS across request chains using each microservice."""
    demands: dict[str, float] = {}
    for svc in ctx.services:
        chains = _SVC_CHAIN_KEY.get(svc.service, ["browse"])
        demands[svc.service] = round(sum(ctx.demand_rps.get(c, 0.0) for c in chains), 4)
    return demands


def check_problem_feasibility(
    ctx: OptimizationProblemContext,
    headroom_fraction: float,
) -> list[str]:
    """Analytical necessary condition check before running optimization solvers."""
    reasons: list[str] = []
    avail_nodes = [n for n in ctx.nodes if n.ready and n.schedulable]
    if not avail_nodes:
        reasons.append("No ready, schedulable worker nodes are available.")
        return reasons

    total_cpu_cap = sum(n.cpu_capacity_cores * (1.0 - headroom_fraction) for n in avail_nodes)
    total_mem_cap = sum(n.memory_capacity_mb * (1.0 - headroom_fraction) for n in avail_nodes)
    max_single_node_cpu = max(n.cpu_capacity_cores * (1.0 - headroom_fraction) for n in avail_nodes)
    max_single_node_mem = max(n.memory_capacity_mb * (1.0 - headroom_fraction) for n in avail_nodes)

    demands = compute_service_demands(ctx)
    min_req_cpu_total = 0.0
    min_req_mem_total = 0.0

    for svc in ctx.services:
        lam = demands.get(svc.service, 0.0)
        needed_reps = max(
            svc.min_replicas,
            math.ceil((1.05 * lam) / max(0.1, svc.replica_capacity_rps)) if lam > 0 else 1,
        )
        if needed_reps > svc.max_replicas:
            reasons.append(
                f"Service '{svc.service}' requires {needed_reps} replicas for "
                f"{lam:.1f} RPS (cap {svc.replica_capacity_rps}/rep), "
                f"exceeding max_replicas={svc.max_replicas}."
            )
        per_rep_cpu = svc.cpu_request_cores + (lam / max(1, needed_reps)) * svc.cpu_per_rps_cores
        if per_rep_cpu > max_single_node_cpu:
            reasons.append(
                f"Single replica of '{svc.service}' ({per_rep_cpu:.3f} CPU cores) exceeds largest "
                f"available node capacity ({max_single_node_cpu:.3f} cores)."
            )
        if svc.memory_request_mb > max_single_node_mem:
            reasons.append(
                f"Single replica of '{svc.service}' ({svc.memory_request_mb:.1f} MiB) exceeds "
                f"largest available node memory ({max_single_node_mem:.1f} MiB)."
            )
        min_req_cpu_total += needed_reps * per_rep_cpu
        min_req_mem_total += needed_reps * svc.memory_request_mb

    if min_req_cpu_total > total_cpu_cap + 1e-6:
        reasons.append(
            f"Aggregate minimum CPU demand ({min_req_cpu_total:.2f} cores) exceeds cluster "
            f"headroom capacity ({total_cpu_cap:.2f} cores)."
        )
    if min_req_mem_total > total_mem_cap + 1e-6:
        reasons.append(
            f"Aggregate minimum Memory demand ({min_req_mem_total:.1f} MiB) exceeds cluster "
            f"headroom capacity ({total_mem_cap:.1f} MiB)."
        )
    return reasons


def evaluate_placement(
    ctx: OptimizationProblemContext,
    y_mat: np.ndarray,
    *,
    headroom_fraction: float = 0.10,
    migration_budget: int | None = None,
) -> EvaluationResult:
    """Evaluate hard constraints and the 5 separate mathematical objectives for matrix Y."""
    n_svc = len(ctx.services)
    n_node = len(ctx.nodes)
    y = np.rint(y_mat).astype(int).reshape((n_svc, n_node))
    y = np.maximum(y, 0)

    demands = compute_service_demands(ctx)
    violations: list[str] = []
    g_vals: list[float] = []

    # 1. Node availability constraint: y[i, n] == 0 for non-schedulable / unready nodes
    unavail_sum = 0
    for j, node in enumerate(ctx.nodes):
        if not (node.ready and node.schedulable):
            cnt = int(np.sum(y[:, j]))
            unavail_sum += cnt
            if cnt > 0:
                violations.append(
                    f"Node '{node.name}' is unavailable/non-schedulable but holds {cnt} replicas."
                )
    g_vals.append(float(unavail_sum))

    # Precompute node loads
    avail_indices = [j for j, n in enumerate(ctx.nodes) if n.ready and n.schedulable]
    svc_reps = np.sum(y, axis=1)
    svc_cpu_per_rep = np.zeros(n_svc, dtype=float)
    svc_mem_per_rep = np.zeros(n_svc, dtype=float)
    for i, svc in enumerate(ctx.services):
        r_i = max(1, int(svc_reps[i]))
        lam = demands[svc.service]
        svc_cpu_per_rep[i] = svc.cpu_request_cores + (lam / r_i) * svc.cpu_per_rps_cores
        svc_mem_per_rep[i] = svc.memory_request_mb

    # 2. Replica bounds and demand feasibility per service
    for i, svc in enumerate(ctx.services):
        r_i = int(svc_reps[i])
        g_vals.append(float(svc.min_replicas - r_i))
        g_vals.append(float(r_i - svc.max_replicas))
        if r_i < svc.min_replicas:
            violations.append(f"{svc.service}: replicas {r_i} < min {svc.min_replicas}")
        if r_i > svc.max_replicas:
            violations.append(f"{svc.service}: replicas {r_i} > max {svc.max_replicas}")

        lam = demands[svc.service]
        if lam > 0:
            cap = r_i * svc.replica_capacity_rps
            deficit = 1.05 * lam - cap
            g_vals.append(float(deficit))
            if deficit > 1e-6:
                violations.append(
                    f"{svc.service}: capacity {cap:.1f} RPS < 1.05x demand ({1.05 * lam:.1f} RPS)"
                )
        else:
            g_vals.append(-1.0)

    # 3. Node CPU and Memory headroom constraints
    node_allocations: list[NodeAllocationOut] = []
    cpu_utils: list[float] = []
    mem_utils: list[float] = []
    total_avail_cpu = 0.0
    total_avail_mem = 0.0
    total_used_cpu = 0.0
    total_used_mem = 0.0

    for j, node in enumerate(ctx.nodes):
        alloc_cpu = float(np.sum(y[:, j] * svc_cpu_per_rep))
        alloc_mem = float(np.sum(y[:, j] * svc_mem_per_rep))
        max_cpu = node.cpu_capacity_cores * (1.0 - headroom_fraction)
        max_mem = node.memory_capacity_mb * (1.0 - headroom_fraction)

        if node.ready and node.schedulable:
            g_vals.append(float(alloc_cpu - max_cpu))
            g_vals.append(float(alloc_mem - max_mem))
            if alloc_cpu > max_cpu + 1e-6:
                violations.append(
                    f"Node '{node.name}' CPU {alloc_cpu:.3f} > limit {max_cpu:.3f} cores"
                )
            if alloc_mem > max_mem + 1e-6:
                violations.append(
                    f"Node '{node.name}' Memory {alloc_mem:.1f} > limit {max_mem:.1f} MiB"
                )
            cpu_u = alloc_cpu / max(1e-6, node.cpu_capacity_cores)
            mem_u = alloc_mem / max(1e-6, node.memory_capacity_mb)
            cpu_utils.append(cpu_u)
            mem_utils.append(mem_u)
            total_avail_cpu += node.cpu_capacity_cores
            total_avail_mem += node.memory_capacity_mb
            total_used_cpu += alloc_cpu
            total_used_mem += alloc_mem

        svcs_on_node = {
            ctx.services[i].service: int(y[i, j]) for i in range(n_svc) if y[i, j] > 0
        }
        node_allocations.append(
            NodeAllocationOut(
                node=node.name,
                ready=node.ready,
                schedulable=node.schedulable,
                cpu_capacity_cores=round(node.cpu_capacity_cores, 3),
                memory_capacity_mb=round(node.memory_capacity_mb, 1),
                cpu_allocated_cores=round(alloc_cpu, 4),
                memory_allocated_mb=round(alloc_mem, 1),
                cpu_utilization_pct=round((alloc_cpu / node.cpu_capacity_cores) * 100.0, 2),
                memory_utilization_pct=round((alloc_mem / node.memory_capacity_mb) * 100.0, 2),
                remaining_cpu_cores=round(node.cpu_capacity_cores - alloc_cpu, 4),
                remaining_memory_mb=round(node.memory_capacity_mb - alloc_mem, 1),
                services=svcs_on_node,
            )
        )

    # 4. Objective 2 (Interference) + Objective 5 (Migration)
    total_pairs = 0
    empirical_pairs = 0
    unmeasured_pairs = 0
    svc_interference: dict[str, float] = {s.service: 0.0 for s in ctx.services}
    j_intf = 0.0

    for j in avail_indices:
        node = ctx.nodes[j]
        active = [i for i in range(n_svc) if y[i, j] > 0]
        for i in active:
            svc_a = ctx.services[i]
            crit_w = 1.6 if svc_a.criticality == "critical" else 1.0
            node_intf_i = 0.0
            for m in active:
                if m == i:
                    continue
                svc_b = ctx.services[m]
                total_pairs += 1
                key_a = "checkout" if svc_a.criticality == "critical" else svc_a.service
                key_b = "cpu_intensive" if svc_b.service == "background-workers" else svc_b.service
                measured = ctx.interference_matrix.get((key_a, key_b))
                if measured is not None:
                    empirical_pairs += 1
                    pair_intf = max(0.0, float(measured))
                else:
                    unmeasured_pairs += 1
                    # Resource-aware fallback estimator; missing cell never silently treated as 0
                    u_cpu = y[m, j] * svc_cpu_per_rep[m]
                    u_mem = y[m, j] * svc_mem_per_rep[m]
                    pair_intf = (
                        svc_a.cpu_sensitivity * (u_cpu / max(1e-6, node.cpu_capacity_cores))
                        + svc_a.memory_sensitivity * (u_mem / max(1e-6, node.memory_capacity_mb))
                    )
                node_intf_i += pair_intf
            svc_interference[svc_a.service] += node_intf_i
            j_intf += crit_w * node_intf_i

    coverage_pct = round((empirical_pairs / total_pairs) * 100.0, 2) if total_pairs > 0 else 0.0

    # Migration count & J_mig
    raw_delta_sum = 0
    j_mig = 0.0
    for i, svc in enumerate(ctx.services):
        p_w = 1.5 if svc.criticality == "critical" else 1.0
        for j, node in enumerate(ctx.nodes):
            y0 = ctx.current_placement.get(svc.service, {}).get(node.name, 0)
            diff = abs(int(y[i, j]) - y0)
            raw_delta_sum += diff
            j_mig += p_w * diff
    total_migrations = math.ceil(raw_delta_sum / 2)

    if migration_budget is not None:
        g_vals.append(float(total_migrations - migration_budget))
        if total_migrations > migration_budget:
            violations.append(
                f"Migrations {total_migrations} exceed configured budget {migration_budget}"
            )

    # 5. Per-service predicted latency & DAG chain latency (J_SLA)
    svc_latency_ms: dict[str, float] = {}
    service_allocations: list[ServiceAllocationOut] = []
    for i, svc in enumerate(ctx.services):
        r_i = max(1, int(svc_reps[i]))
        lam = demands[svc.service]
        rho = min(0.95, lam / max(0.1, r_i * svc.replica_capacity_rps))
        intf_factor = 1.0 + svc_interference[svc.service]
        lat = svc.base_latency_ms * intf_factor / max(0.05, 1.0 - rho)
        svc_latency_ms[svc.service] = round(lat, 2)
        cur_r = sum(ctx.current_placement.get(svc.service, {}).values())
        dist = {ctx.nodes[j].name: int(y[i, j]) for j in range(n_node) if y[i, j] > 0}
        service_allocations.append(
            ServiceAllocationOut(
                service=svc.service,
                current_replicas=cur_r,
                recommended_replicas=r_i,
                replica_delta=r_i - cur_r,
                predicted_rps=round(lam, 2),
                node_distribution=dist,
                utilization_ratio=round(lam / max(0.1, r_i * svc.replica_capacity_rps), 4),
                predicted_latency_ms=round(lat, 2),
            )
        )

    chain_latencies: dict[str, float] = {}
    j_sla = 0.0
    violating_chains = 0
    sla_chains = 0

    svc_index = {s.service: idx for idx, s in enumerate(ctx.services)}
    for chain in SERVICE_CHAIN_BLUEPRINTS:
        if chain.id == "checkout":
            # DAG with parallel branch: payment || shipping
            seq_svcs = ["gateway", "cart", "inventory", "pricing", "order", "notification"]
            seq_lat = sum(svc_latency_ms.get(s, 12.0) for s in seq_svcs)
            par_lat = max(
                svc_latency_ms.get("payment", 25.0),
                svc_latency_ms.get("shipping", 20.0),
            )
            total_c = seq_lat + par_lat
        else:
            total_c = sum(svc_latency_ms.get(s, 12.0) for s in chain.services)

        # Remote-hop bridge penalty if connected edge endpoints share no common node
        for edge in chain.edges:
            u_idx = svc_index.get(edge.from_service)
            v_idx = svc_index.get(edge.to_service)
            if u_idx is not None and v_idx is not None:
                shared = np.any((y[u_idx] > 0) & (y[v_idx] > 0))
                if not shared:
                    total_c += 1.5

        chain_latencies[chain.id] = round(total_c, 2)
        if chain.target_sla_ms is not None:
            sla_chains += 1
            pi = _CHAIN_PRIORITY.get(chain.id, 1.0)
            ratio = total_c / chain.target_sla_ms
            if total_c > chain.target_sla_ms:
                violating_chains += 1
                j_sla += pi * (ratio - 1.0)
            j_sla += 0.05 * pi * ratio

    checkout_lat = chain_latencies.get("checkout", 0.0)
    sla_viol_rate = round(violating_chains / max(1, sla_chains), 4)

    # Objective 3: Balance (CPU + Memory std across schedulable nodes)
    j_bal = (
        0.5 * (float(np.std(cpu_utils)) + float(np.std(mem_utils)))
        if len(cpu_utils) > 1
        else 0.0
    )

    # Objective 4: Normalized Resource Cost
    j_cost = 0.5 * (
        (total_used_cpu / max(1e-6, total_avail_cpu))
        + (total_used_mem / max(1e-6, total_avail_mem))
    )

    feasible = len(violations) == 0 and all(g <= 1e-6 for g in g_vals)
    return EvaluationResult(
        feasible=feasible,
        g_constraints=g_vals,
        violations=violations,
        objectives=(
            round(j_sla, 4),
            round(j_intf, 4),
            round(j_bal, 4),
            round(j_cost, 4),
            round(j_mig, 4),
        ),
        checkout_latency_ms=checkout_lat,
        sla_violation_rate=sla_viol_rate,
        chain_latencies_ms=chain_latencies,
        total_replicas=int(np.sum(y)),
        total_migrations=total_migrations,
        interference_coverage_pct=coverage_pct,
        unmeasured_pairs_count=unmeasured_pairs,
        node_allocations=node_allocations,
        service_allocations=service_allocations,
    )


def repair_placement(
    ctx: OptimizationProblemContext,
    y_raw: np.ndarray,
    *,
    headroom_fraction: float = 0.10,
) -> np.ndarray:
    """Repair integer matrix Y toward replica bounds, availability, and capacity headroom."""
    n_svc = len(ctx.services)
    n_node = len(ctx.nodes)
    y = np.rint(y_raw).astype(int).reshape((n_svc, n_node))
    y = np.maximum(y, 0)

    avail = [j for j, n in enumerate(ctx.nodes) if n.ready and n.schedulable]
    unavail = [j for j, n in enumerate(ctx.nodes) if not (n.ready and n.schedulable)]
    if unavail:
        y[:, unavail] = 0
    if not avail:
        return y

    demands = compute_service_demands(ctx)

    # First ensure minimum required replicas & cap max replicas per service
    for i, svc in enumerate(ctx.services):
        lam = demands[svc.service]
        req_min = max(
            svc.min_replicas,
            math.ceil((1.06 * lam) / max(0.1, svc.replica_capacity_rps)) if lam > 0 else 1,
        )
        req_min = min(req_min, svc.max_replicas)
        cur_sum = int(np.sum(y[i, avail]))

        while cur_sum < req_min:
            # Place on least loaded available node
            node_loads = [
                float(np.sum(y[:, j])) / max(0.1, ctx.nodes[j].cpu_capacity_cores) for j in avail
            ]
            best_j = avail[int(np.argmin(node_loads))]
            y[i, best_j] += 1
            cur_sum += 1

        while cur_sum > svc.max_replicas:
            populated = [j for j in avail if y[i, j] > 0]
            if not populated:
                break
            max_j = max(populated, key=lambda j: y[i, j])
            y[i, max_j] -= 1
            cur_sum -= 1

    # Next shift excess load off any node exceeding CPU/memory headroom if space exists elsewhere
    for j in avail:
        node = ctx.nodes[j]
        max_cpu = node.cpu_capacity_cores * (1.0 - headroom_fraction)
        max_mem = node.memory_capacity_mb * (1.0 - headroom_fraction)
        for _ in range(12):
            cur_cpu = sum(
                y[i, j]
                * (
                    ctx.services[i].cpu_request_cores
                    + (demands[ctx.services[i].service] / max(1, int(np.sum(y[i]))))
                    * ctx.services[i].cpu_per_rps_cores
                )
                for i in range(n_svc)
            )
            cur_mem = sum(y[i, j] * ctx.services[i].memory_request_mb for i in range(n_svc))
            if cur_cpu <= max_cpu and cur_mem <= max_mem:
                break
            movable = [i for i in range(n_svc) if y[i, j] > 0]
            if not movable:
                break
            svc_pick = max(movable, key=lambda idx: ctx.services[idx].cpu_request_cores)
            other_nodes = [oj for oj in avail if oj != j]
            if not other_nodes:
                break
            target_j = min(other_nodes, key=lambda oj: int(np.sum(y[:, oj])))
            y[svc_pick, j] -= 1
            y[svc_pick, target_j] += 1

    return y


def eval_to_schema(
    ev: EvaluationResult,
    *,
    solution_key: str,
    source_algorithm: str,
    is_selected: bool = False,
    is_pareto: bool = False,
    weighted_score: float | None = None,
    rationale: str | None = None,
) -> OptimizationSolutionOut:
    return OptimizationSolutionOut(
        solution_key=solution_key,
        source_algorithm=source_algorithm,
        is_selected=is_selected,
        is_pareto=is_pareto,
        feasible=ev.feasible,
        constraint_violations=ev.violations,
        objectives=ObjectiveValuesOut(
            j_sla=ev.objectives[0],
            j_intf=ev.objectives[1],
            j_bal=ev.objectives[2],
            j_cost=ev.objectives[3],
            j_mig=ev.objectives[4],
        ),
        weighted_compromise_score=weighted_score,
        checkout_latency_ms=ev.checkout_latency_ms,
        sla_violation_rate=ev.sla_violation_rate,
        chain_latencies_ms=ev.chain_latencies_ms,
        total_replicas=ev.total_replicas,
        total_migrations=ev.total_migrations,
        interference_coverage_pct=ev.interference_coverage_pct,
        unmeasured_pairs_count=ev.unmeasured_pairs_count,
        node_allocations=ev.node_allocations,
        service_allocations=ev.service_allocations,
        selection_rationale=rationale,
    )
