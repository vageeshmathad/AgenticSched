"""Mathematical, constraint, Pareto-dominance, and API tests for Phase 7 Optimization."""

import numpy as np
from fastapi.testclient import TestClient

from app.optimization.context import OptimizationProblemContext
from app.optimization.evaluator import evaluate_placement
from app.optimization.solvers import solve_greedy_baseline, solve_milp_reference, solve_nsga2
from app.schemas.common import DataProvenance
from app.schemas.optimization import NodeCapacityInput, ServiceProfileInput


def _small_hand_verifiable_ctx(
    measured_matrix: dict[tuple[str, str], float | None] | None = None,
) -> OptimizationProblemContext:
    nodes = [
        NodeCapacityInput(
            name="cp",
            role="control-plane",
            ready=True,
            schedulable=False,
            cpu_capacity_cores=2.0,
            memory_capacity_mb=2048.0,
            provenance=DataProvenance.SYNTHETIC,
        ),
        NodeCapacityInput(
            name="w1",
            role="worker",
            ready=True,
            schedulable=True,
            cpu_capacity_cores=2.0,
            memory_capacity_mb=1024.0,
            provenance=DataProvenance.SYNTHETIC,
        ),
        NodeCapacityInput(
            name="w2",
            role="worker",
            ready=True,
            schedulable=True,
            cpu_capacity_cores=2.0,
            memory_capacity_mb=1024.0,
            provenance=DataProvenance.SYNTHETIC,
        ),
    ]
    services = [
        ServiceProfileInput(
            service="gateway",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="cart",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="inventory",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="pricing",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="payment",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=30.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="shipping",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=20.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="order",
            criticality="critical",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
        ServiceProfileInput(
            service="notification",
            criticality="normal",
            cpu_request_cores=0.20,
            memory_request_mb=200.0,
            cpu_per_rps_cores=0.0,
            replica_capacity_rps=20.0,
            base_latency_ms=10.0,
            min_replicas=1,
            max_replicas=3,
        ),
    ]
    return OptimizationProblemContext(
        nodes=nodes,
        services=services,
        current_placement={s.service: {"w1": 1} for s in services},
        demand_rps={"login": 0.0, "browse": 0.0, "cart": 0.0, "checkout": 5.0, "background": 0.0},
        interference_matrix=measured_matrix or {},
        interference_measured_cells=len(measured_matrix or {}),
        interference_total_cells=4,
        data_source="unit_test",
        data_provenance=DataProvenance.SYNTHETIC,
        kubernetes_reachable=False,
        prometheus_reachable=False,
    )


def test_hand_verifiable_constraints_parallel_dag_and_asymmetric_interference() -> None:
    ctx = _small_hand_verifiable_ctx()

    # Balanced valid placement: 4 services on w1 (800 MiB <= 921.6), 4 on w2 (800 MiB)
    y_valid = np.zeros((8, 3), dtype=int)
    for i in range(4):
        y_valid[i, 1] = 1
    for i in range(4, 8):
        y_valid[i, 2] = 1

    ev_valid = evaluate_placement(ctx, y_valid, headroom_fraction=0.10)
    assert ev_valid.feasible is True
    assert ev_valid.total_replicas == 8
    assert ev_valid.interference_coverage_pct == 0.0
    assert ev_valid.unmeasured_pairs_count > 0

    # Checkout DAG has payment || shipping in parallel -> max(payment, shipping) < seq sum
    seq_sum = sum(sa.predicted_latency_ms for sa in ev_valid.service_allocations)
    assert ev_valid.chain_latencies_ms["checkout"] < seq_sum

    # Putting 1 replica on unschedulable control-plane node must fail
    y_bad_node = y_valid.copy()
    y_bad_node[0, 0] = 1
    ev_bad_node = evaluate_placement(ctx, y_bad_node, headroom_fraction=0.10)
    assert ev_bad_node.feasible is False
    assert any("unavailable" in v.lower() for v in ev_bad_node.violations)

    # Putting 5 services on w1 (1000 MiB > 921.6 MiB headroom) must fail memory constraint
    y_over_mem = np.zeros((8, 3), dtype=int)
    for i in range(5):
        y_over_mem[i, 1] = 1
    for i in range(5, 8):
        y_over_mem[i, 2] = 1
    ev_mem = evaluate_placement(ctx, y_over_mem, headroom_fraction=0.10)
    assert ev_mem.feasible is False
    assert any("Memory" in v for v in ev_mem.violations)

    # Asymmetric matrix test: s_ab != s_ba changes J_intf directionally
    ctx_asym = _small_hand_verifiable_ctx(
        measured_matrix={("checkout", "notification"): 0.80, ("notification", "checkout"): 0.05}
    )
    ev_asym = evaluate_placement(ctx_asym, y_valid, headroom_fraction=0.10)
    assert ev_asym.interference_coverage_pct > 0.0

    # MILP & NSGA-II both find valid feasible placements on small test cluster
    milp_out = solve_milp_reference(ctx, headroom_fraction=0.10)
    assert milp_out.status == "feasible"
    assert milp_out.solutions[0][1].feasible is True

    nsga_out = solve_nsga2(ctx, population_size=20, generations=10, seed=7)
    assert nsga_out.status == "feasible"
    assert all(ev.feasible for _, ev in nsga_out.solutions)
    greedy_out = solve_greedy_baseline(ctx, headroom_fraction=0.10)
    assert greedy_out.solutions[0][1].feasible is True


def test_infeasible_scenarios_never_marked_feasible(test_client: TestClient) -> None:
    resp = test_client.post(
        "/api/v1/optimization/run",
        json={
            "scenario": "flash_sale",
            "source": "synthetic_experiment",
            "algorithm": "compare_all",
            "demand_override_rps": {"checkout": 450.0},
            "population_size": 16,
            "generations": 8,
            "seed": 42,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["feasible"] is False
    assert body["status"] == "infeasible"
    assert body["selected_recommendation"] is None
    assert len(body["infeasibility_reasons"]) >= 1


def test_compare_all_pareto_reproducibility_and_apis(test_client: TestClient) -> None:
    payload = {
        "scenario": "flash_sale",
        "source": "synthetic_experiment",
        "algorithm": "compare_all",
        "population_size": 24,
        "generations": 15,
        "seed": 42,
        "repeat_seeds": 2,
    }
    r1 = test_client.post("/api/v1/optimization/run", json=payload)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["feasible"] is True
    assert d1["status"] == "completed"
    assert d1["proposal_only"] is True
    assert d1["data_provenance"] == "synthetic"
    assert d1["selected_recommendation"] is not None
    assert d1["pareto_count"] >= 1

    # Verify non-dominance & hard feasibility across every Pareto point
    pareto = d1["pareto_solutions"]
    for p in pareto:
        assert p["feasible"] is True
    for i, a in enumerate(pareto):
        oa = [
            a["objectives"]["j_sla"],
            a["objectives"]["j_intf"],
            a["objectives"]["j_bal"],
            a["objectives"]["j_cost"],
            a["objectives"]["j_mig"],
        ]
        for j, b in enumerate(pareto):
            if i == j:
                continue
            ob = [
                b["objectives"]["j_sla"],
                b["objectives"]["j_intf"],
                b["objectives"]["j_bal"],
                b["objectives"]["j_cost"],
                b["objectives"]["j_mig"],
            ]
            assert not (
                all(vb <= va for vb, va in zip(ob, oa, strict=True))
                and any(vb < va for vb, va in zip(ob, oa, strict=True))
            )

    # All 4 comparators returned with repeat std tracking
    algos = {b["algorithm"]: b for b in d1["baseline_comparisons"]}
    assert {"current_k8s", "greedy", "milp", "nsga2"} == set(algos.keys())
    assert algos["nsga2"]["runs_count"] == 2
    assert algos["nsga2"]["feasible_rate"] == 1.0

    # Deterministic seed reproducibility check
    r2 = test_client.post("/api/v1/optimization/run", json={**payload, "repeat_seeds": 1})
    assert r2.status_code == 200
    d2 = r2.json()
    assert (
        d2["selected_recommendation"]["objectives"]
        == d1["selected_recommendation"]["objectives"]
    )

    # Query persisted endpoints
    run_id = d1["id"]
    assert test_client.get("/api/v1/optimization/readiness").status_code == 200
    assert test_client.get("/api/v1/optimization/overview").status_code == 200
    assert test_client.get("/api/v1/optimization/status").json()["status"] == "active"
    assert len(test_client.get("/api/v1/optimization/history").json()) >= 2
    assert len(test_client.get(f"/api/v1/optimization/runs/{run_id}/pareto").json()) == len(pareto)
    assert test_client.get(f"/api/v1/optimization/runs/{run_id}/recommendation").status_code == 200
    assert len(test_client.get(f"/api/v1/optimization/runs/{run_id}/comparison").json()) == 4
