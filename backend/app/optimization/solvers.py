"""Solvers: Current K8s Baseline, Resource-Aware Greedy, pymoo NSGA-II, and HiGHS MILP."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.config import Config
from pymoo.core.problem import ElementwiseProblem
from pymoo.core.repair import Repair
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.operators.sampling.rnd import IntegerRandomSampling
from pymoo.optimize import minimize as pymoo_minimize
from scipy.optimize import Bounds, LinearConstraint, milp

from app.optimization.context import OptimizationProblemContext
from app.optimization.evaluator import (
    EvaluationResult,
    compute_service_demands,
    eval_to_schema,
    evaluate_placement,
    repair_placement,
)
from app.schemas.common import OptimizerWeights
from app.schemas.optimization import OptimizationSolutionOut

Config.warnings["not_compiled"] = False


@dataclass(slots=True)
class SolverRunOutput:
    """Uniform output returned by any placement solver."""

    algorithm: str
    runtime_ms: float
    status: str
    solutions: list[tuple[np.ndarray, EvaluationResult]]
    notes: str | None = None


def current_placement_matrix(ctx: OptimizationProblemContext) -> np.ndarray:
    """Build current Kubernetes replica matrix Y0 (S x N)."""
    y0 = np.zeros((len(ctx.services), len(ctx.nodes)), dtype=int)
    node_idx = {n.name: j for j, n in enumerate(ctx.nodes)}
    for i, svc in enumerate(ctx.services):
        for n_name, cnt in ctx.current_placement.get(svc.service, {}).items():
            if n_name in node_idx:
                y0[i, node_idx[n_name]] = int(cnt)
    return y0


def solve_current_baseline(
    ctx: OptimizationProblemContext,
    *,
    headroom_fraction: float = 0.10,
    migration_budget: int | None = None,
) -> SolverRunOutput:
    started = time.perf_counter()
    y0 = current_placement_matrix(ctx)
    ev = evaluate_placement(
        ctx,
        y0,
        headroom_fraction=headroom_fraction,
        migration_budget=migration_budget,
    )
    elapsed = round((time.perf_counter() - started) * 1000.0, 2)
    return SolverRunOutput(
        algorithm="current_k8s",
        runtime_ms=elapsed,
        status="evaluated",
        solutions=[(y0, ev)],
        notes="Existing Kubernetes deployment replica placement evaluated under target demand.",
    )


def solve_greedy_baseline(
    ctx: OptimizationProblemContext,
    *,
    headroom_fraction: float = 0.10,
    migration_budget: int | None = None,
) -> SolverRunOutput:
    """Deterministic resource-aware + interference-avoiding greedy placement heuristic."""
    started = time.perf_counter()
    n_svc = len(ctx.services)
    n_node = len(ctx.nodes)
    y = np.zeros((n_svc, n_node), dtype=int)

    avail = [j for j, n in enumerate(ctx.nodes) if n.ready and n.schedulable]
    if not avail:
        ev = evaluate_placement(ctx, y, headroom_fraction=headroom_fraction)
        return SolverRunOutput(
            algorithm="greedy",
            runtime_ms=round((time.perf_counter() - started) * 1000.0, 2),
            status="infeasible",
            solutions=[(y, ev)],
            notes="No available worker nodes.",
        )

    demands = compute_service_demands(ctx)
    node_cpu_used = np.zeros(n_node, dtype=float)
    node_mem_used = np.zeros(n_node, dtype=float)

    # Order services highest criticality + demand first so critical chains get cleanest nodes
    crit_rank = {"critical": 0, "high": 1, "normal": 2, "deferrable": 3}
    order = sorted(
        range(n_svc),
        key=lambda i: (
            crit_rank.get(ctx.services[i].criticality, 2),
            -demands[ctx.services[i].service],
        ),
    )

    for i in order:
        svc = ctx.services[i]
        lam = demands[svc.service]
        # Target enough replicas to keep rho <= 0.72 where allowed by max_replicas
        rep_target = max(
            svc.min_replicas,
            math.ceil((1.35 * lam) / max(0.1, svc.replica_capacity_rps)) if lam > 0 else 1,
        )
        rep_target = min(svc.max_replicas, max(svc.min_replicas, rep_target))

        per_rep_cpu = svc.cpu_request_cores + (lam / rep_target) * svc.cpu_per_rps_cores
        for _ in range(rep_target):
            candidates: list[tuple[float, int]] = []
            for j in avail:
                node = ctx.nodes[j]
                max_c = node.cpu_capacity_cores * (1.0 - headroom_fraction)
                max_m = node.memory_capacity_mb * (1.0 - headroom_fraction)
                fits_cpu = node_cpu_used[j] + per_rep_cpu <= max_c
                fits_mem = node_mem_used[j] + svc.memory_request_mb <= max_m
                if fits_cpu and fits_mem:
                    has_bg = any(
                        y[m, j] > 0 and ctx.services[m].criticality == "deferrable"
                        for m in range(n_svc)
                    )
                    bg_pen = 0.25 if (has_bg and svc.criticality == "critical") else 0.0
                    cur_on = ctx.current_placement.get(svc.service, {}).get(node.name, 0)
                    mig_bonus = -0.05 if cur_on > y[i, j] else 0.0
                    score = (node_cpu_used[j] / max_c) + bg_pen + mig_bonus + 0.05 * y[i, j]
                    candidates.append((score, j))
            if candidates:
                best_j = min(candidates)[1]
            else:
                best_j = min(avail, key=lambda j: node_cpu_used[j])
            y[i, best_j] += 1
            node_cpu_used[best_j] += per_rep_cpu
            node_mem_used[best_j] += svc.memory_request_mb

    ev = evaluate_placement(
        ctx,
        y,
        headroom_fraction=headroom_fraction,
        migration_budget=migration_budget,
    )
    return SolverRunOutput(
        algorithm="greedy",
        runtime_ms=round((time.perf_counter() - started) * 1000.0, 2),
        status="feasible" if ev.feasible else "infeasible",
        solutions=[(y, ev)],
        notes="Criticality-first greedy heuristic targeting <=74% replica utilization and spread.",
    )


class _PlacementRepair(Repair):
    def __init__(self, ctx: OptimizationProblemContext, headroom_fraction: float) -> None:
        super().__init__()
        self.ctx = ctx
        self.headroom_fraction = headroom_fraction

    def _do(self, problem, X, **kwargs):  # noqa: ANN001, ANN003
        repaired = np.empty_like(X, dtype=int)
        for idx, row in enumerate(X):
            repaired[idx] = repair_placement(
                self.ctx, row, headroom_fraction=self.headroom_fraction
            ).reshape(-1)
        return repaired


class _SchedulingPymooProblem(ElementwiseProblem):
    def __init__(
        self,
        ctx: OptimizationProblemContext,
        headroom_fraction: float,
        migration_budget: int | None,
    ) -> None:
        self.ctx = ctx
        self.headroom_fraction = headroom_fraction
        self.migration_budget = migration_budget

        n_svc = len(ctx.services)
        n_node = len(ctx.nodes)
        sample_ev = evaluate_placement(
            ctx,
            np.ones((n_svc, n_node), dtype=int),
            headroom_fraction=headroom_fraction,
            migration_budget=migration_budget,
        )

        xl = np.zeros(n_svc * n_node, dtype=int)
        xu = np.zeros(n_svc * n_node, dtype=int)
        for i, svc in enumerate(ctx.services):
            for j, node in enumerate(ctx.nodes):
                xu[i * n_node + j] = svc.max_replicas if (node.ready and node.schedulable) else 0

        super().__init__(
            n_var=n_svc * n_node,
            n_obj=5,
            n_ieq_constr=len(sample_ev.g_constraints),
            xl=xl,
            xu=xu,
            vtype=int,
        )

    def _evaluate(self, x, out, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        ev = evaluate_placement(
            self.ctx,
            x,
            headroom_fraction=self.headroom_fraction,
            migration_budget=self.migration_budget,
        )
        out["F"] = list(ev.objectives)
        out["G"] = ev.g_constraints


def solve_nsga2(
    ctx: OptimizationProblemContext,
    *,
    population_size: int = 40,
    generations: int = 30,
    seed: int = 42,
    headroom_fraction: float = 0.10,
    migration_budget: int | None = None,
) -> SolverRunOutput:
    """Multi-objective pymoo NSGA-II optimizer producing a feasible 5D Pareto front."""
    started = time.perf_counter()
    problem = _SchedulingPymooProblem(ctx, headroom_fraction, migration_budget)
    algorithm = NSGA2(
        pop_size=population_size,
        sampling=IntegerRandomSampling(),
        crossover=SBX(prob=0.9, eta=10),
        mutation=PM(prob=0.15, eta=15),
        repair=_PlacementRepair(ctx, headroom_fraction),
        eliminate_duplicates=True,
    )
    res = pymoo_minimize(
        problem,
        algorithm,
        ("n_gen", generations),
        seed=seed,
        verbose=False,
    )

    elapsed = round((time.perf_counter() - started) * 1000.0, 2)
    candidates: list[tuple[np.ndarray, EvaluationResult]] = []

    raw_X = res.X if res.X is not None else np.empty((0, problem.n_var))
    if raw_X.ndim == 1 and raw_X.size > 0:
        raw_X = raw_X.reshape(1, -1)

    seen_hashes: set[bytes] = set()
    for row in raw_X:
        y_mat = repair_placement(ctx, row, headroom_fraction=headroom_fraction)
        key = y_mat.tobytes()
        if key in seen_hashes:
            continue
        seen_hashes.add(key)
        ev = evaluate_placement(
            ctx,
            y_mat,
            headroom_fraction=headroom_fraction,
            migration_budget=migration_budget,
        )
        if ev.feasible:
            candidates.append((y_mat, ev))

    # Filter strictly non-dominated Pareto subset among feasible candidates
    pareto: list[tuple[np.ndarray, EvaluationResult]] = []
    for idx_a, (ya, eva) in enumerate(candidates):
        dominated = False
        fa = eva.objectives
        for idx_b, (_, evb) in enumerate(candidates):
            if idx_a == idx_b:
                continue
            fb = evb.objectives
            if all(b <= a for b, a in zip(fb, fa, strict=True)) and any(
                b < a for b, a in zip(fb, fa, strict=True)
            ):
                dominated = True
                break
        if not dominated:
            pareto.append((ya, eva))

    return SolverRunOutput(
        algorithm="nsga2",
        runtime_ms=elapsed,
        status="feasible" if pareto else "infeasible",
        solutions=pareto,
        notes=(
            f"pymoo NSGA-II (pop={population_size}, gen={generations}, seed={seed}) -> "
            f"{len(pareto)} non-dominated feasible Pareto solutions."
        ),
    )


def solve_milp_reference(
    ctx: OptimizationProblemContext,
    *,
    headroom_fraction: float = 0.10,
    migration_budget: int | None = None,
    weights: OptimizerWeights | None = None,
) -> SolverRunOutput:
    """Linearized exact MILP reference using scipy.optimize.milp (HiGHS)."""
    started = time.perf_counter()
    n_svc = len(ctx.services)
    n_node = len(ctx.nodes)
    avail = [j for j, n in enumerate(ctx.nodes) if n.ready and n.schedulable]

    if not avail:
        y0 = np.zeros((n_svc, n_node), dtype=int)
        ev0 = evaluate_placement(ctx, y0, headroom_fraction=headroom_fraction)
        return SolverRunOutput(
            algorithm="milp",
            runtime_ms=round((time.perf_counter() - started) * 1000.0, 2),
            status="infeasible",
            solutions=[(y0, ev0)],
            notes="HiGHS MILP aborted: no schedulable worker nodes.",
        )

    w = weights or OptimizerWeights(
        sla=0.35, interference=0.25, balance=0.15, cost=0.15, migration=0.10
    )
    demands = compute_service_demands(ctx)

    # Variables:
    # 0 .. K-1:         y[i, j] (int replicas)
    # K .. 2K-1:        d_pos[i, j] >= 0 (scaling up / migrating in)
    # 2K .. 3K-1:       d_neg[i, j] >= 0 (scaling down / migrating out)
    # 3K:               U_max >= 0 (minimax CPU utilization for linearized load balance)
    K = n_svc * n_node
    n_vars = 3 * K + 1

    def y_idx(i: int, j: int) -> int:
        return i * n_node + j

    def dp_idx(i: int, j: int) -> int:
        return K + i * n_node + j

    def dn_idx(i: int, j: int) -> int:
        return 2 * K + i * n_node + j

    u_max_idx = 3 * K

    # Linearized cost coefficients
    total_cpu_cap = sum(ctx.nodes[j].cpu_capacity_cores for j in avail)
    c = np.zeros(n_vars, dtype=float)
    for i, svc in enumerate(ctx.services):
        mig_p = 1.5 if svc.criticality == "critical" else 1.0
        for j in range(n_node):
            # Resource cost + small headroom incentive for latency-sensitive critical services
            sla_bonus = -0.04 if svc.criticality == "critical" else 0.0
            c[y_idx(i, j)] = (
                w.cost * (svc.cpu_request_cores / max(0.1, total_cpu_cap))
                + sla_bonus * w.sla
                + w.interference * 0.02 * svc.cpu_sensitivity
            )
            c[dp_idx(i, j)] = w.migration * mig_p * 0.25
            c[dn_idx(i, j)] = w.migration * mig_p * 0.25
    c[u_max_idx] = w.balance * 2.0

    lb = np.zeros(n_vars, dtype=float)
    ub = np.full(n_vars, np.inf, dtype=float)
    integrality = np.zeros(n_vars, dtype=int)
    for i, svc in enumerate(ctx.services):
        for j, node in enumerate(ctx.nodes):
            idx = y_idx(i, j)
            integrality[idx] = 1
            ub[idx] = float(svc.max_replicas) if (node.ready and node.schedulable) else 0.0

    A_rows: list[np.ndarray] = []
    b_lb: list[float] = []
    b_ub: list[float] = []

    # 1. Service replica lower/upper bounds + demand capacity: r_i >= req_min_i
    for i, svc in enumerate(ctx.services):
        lam = demands[svc.service]
        req_min = max(
            svc.min_replicas,
            math.ceil((1.05 * lam) / max(0.1, svc.replica_capacity_rps)) if lam > 0 else 1,
        )
        row = np.zeros(n_vars)
        for j in avail:
            row[y_idx(i, j)] = 1.0
        A_rows.append(row)
        b_lb.append(float(req_min))
        b_ub.append(float(svc.max_replicas))

    # 2. Node CPU & Memory capacity + U_max >= node_cpu_util
    for j in avail:
        node = ctx.nodes[j]
        max_cpu = node.cpu_capacity_cores * (1.0 - headroom_fraction)
        max_mem = node.memory_capacity_mb * (1.0 - headroom_fraction)

        cpu_row = np.zeros(n_vars)
        mem_row = np.zeros(n_vars)
        bal_row = np.zeros(n_vars)
        for i, svc in enumerate(ctx.services):
            # Conservative linear CPU load per replica based on minimum replica demand
            lam = demands[svc.service]
            req_min = max(
                1,
                math.ceil((1.05 * lam) / max(0.1, svc.replica_capacity_rps)) if lam > 0 else 1,
            )
            est_cpu = svc.cpu_request_cores + (lam / req_min) * svc.cpu_per_rps_cores
            cpu_row[y_idx(i, j)] = est_cpu
            mem_row[y_idx(i, j)] = svc.memory_request_mb
            bal_row[y_idx(i, j)] = est_cpu / max(1e-6, node.cpu_capacity_cores)

        A_rows.append(cpu_row)
        b_lb.append(-np.inf)
        b_ub.append(max_cpu)

        A_rows.append(mem_row)
        b_lb.append(-np.inf)
        b_ub.append(max_mem)

        bal_row[u_max_idx] = -1.0
        A_rows.append(bal_row)
        b_lb.append(-np.inf)
        b_ub.append(0.0)

    # 3. Linearized migration identity: y[i, j] - y0[i, j] = d_pos - d_neg
    for i, svc in enumerate(ctx.services):
        for j, node in enumerate(ctx.nodes):
            y0 = float(ctx.current_placement.get(svc.service, {}).get(node.name, 0))
            row = np.zeros(n_vars)
            row[y_idx(i, j)] = 1.0
            row[dp_idx(i, j)] = -1.0
            row[dn_idx(i, j)] = 1.0
            A_rows.append(row)
            b_lb.append(y0)
            b_ub.append(y0)

    # 4. Migration budget constraint if set: 0.5 * sum(d_pos + d_neg) <= migration_budget
    if migration_budget is not None:
        mig_row = np.zeros(n_vars)
        for k in range(K):
            mig_row[K + k] = 0.5
            mig_row[2 * K + k] = 0.5
        A_rows.append(mig_row)
        b_lb.append(-np.inf)
        b_ub.append(float(migration_budget))

    constraints = LinearConstraint(np.vstack(A_rows), b_lb, b_ub)
    sol = milp(c=c, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraints)
    elapsed = round((time.perf_counter() - started) * 1000.0, 2)

    if not sol.success or sol.x is None:
        return SolverRunOutput(
            algorithm="milp",
            runtime_ms=elapsed,
            status="infeasible",
            solutions=[],
            notes=f"HiGHS MILP solver status: {sol.message}",
        )

    y_sol = np.rint(sol.x[:K]).astype(int).reshape((n_svc, n_node))
    ev = evaluate_placement(
        ctx,
        y_sol,
        headroom_fraction=headroom_fraction,
        migration_budget=migration_budget,
    )
    return SolverRunOutput(
        algorithm="milp",
        runtime_ms=elapsed,
        status="feasible" if ev.feasible else "infeasible",
        solutions=[(y_sol, ev)],
        notes=(
            "scipy.optimize.milp (HiGHS) exact linearized reference solver "
            "(ortools DLL blocked by Windows App Control WinError 4551)."
        ),
    )


def select_recommendation(
    solutions: list[tuple[np.ndarray, EvaluationResult]],
    weights: OptimizerWeights,
    source_algorithm: str,
) -> tuple[list[OptimizationSolutionOut], OptimizationSolutionOut | None]:
    """Rank feasible Pareto solutions via transparent normalized weighted compromise."""
    feasible_items = [(y, ev) for y, ev in solutions if ev.feasible]
    if not feasible_items:
        return [], None

    F = np.asarray([ev.objectives for _, ev in feasible_items], dtype=float)
    f_min = np.min(F, axis=0)
    f_max = np.max(F, axis=0)
    span = np.where((f_max - f_min) > 1e-9, f_max - f_min, 1.0)
    F_norm = (F - f_min) / span

    w_vec = np.asarray(
        [weights.sla, weights.interference, weights.balance, weights.cost, weights.migration],
        dtype=float,
    )
    scores = F_norm @ w_vec
    best_idx = int(np.argmin(scores))

    best_ev = feasible_items[best_idx][1]
    rationale = (
        f"Selected from {len(feasible_items)} feasible non-dominated Pareto candidates using "
        f"explicit weights (SLA={weights.sla:.2f}, Intf={weights.interference:.2f}, "
        f"Bal={weights.balance:.2f}, Cost={weights.cost:.2f}, Mig={weights.migration:.2f}). "
        f"Achieves checkout latency {best_ev.checkout_latency_ms:.1f}ms, "
        f"J_intf={best_ev.objectives[1]:.3f}, J_bal={best_ev.objectives[2]:.3f}, "
        f"{best_ev.total_replicas} replicas, and {best_ev.total_migrations} migration(s)."
    )

    out_list: list[OptimizationSolutionOut] = []
    selected_out: OptimizationSolutionOut | None = None
    for idx, (_, ev) in enumerate(feasible_items):
        is_sel = idx == best_idx
        schema_obj = eval_to_schema(
            ev,
            solution_key=f"{source_algorithm}-p{idx + 1}",
            source_algorithm=source_algorithm,
            is_selected=is_sel,
            is_pareto=True,
            weighted_score=round(float(scores[idx]), 4),
            rationale=rationale if is_sel else None,
        )
        out_list.append(schema_obj)
        if is_sel:
            selected_out = schema_obj

    return out_list, selected_out
