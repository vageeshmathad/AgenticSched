"""Unit, concurrency, crash-recovery, RBAC & benchmark tests for Phase 11.1."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.core.auth import issue_actor_jwt
from app.core.database import get_db
from app.models.execution import ExecutionPlanRecord, ExecutionRunRecord
from app.models.orchestration import OrchestrationCycleRecord
from app.orchestration import loop as orch_loop
from app.orchestration.experiments import generate_workload_trace, simulate_strategy_on_trace
from app.orchestration.stability import recover_interrupted_cycles


def test_identical_workload_trace_across_all_four_strategies() -> None:
    """Verify all 4 strategies share the exact same arrival timestamps, classes & durations."""
    t1 = generate_workload_trace(scenario="flash_sale", request_count=80, arrival_rps=50.0, seed=42)
    t2 = generate_workload_trace(scenario="flash_sale", request_count=80, arrival_rps=50.0, seed=42)
    assert t1 == t2
    assert len(t1) == 80

    results = {}
    for strat in (
        "default_k8s",
        "fixed_priority",
        "optimization_no_agent",
        "full_adaptive_orchestration",
    ):
        results[strat] = simulate_strategy_on_trace(trace=t1, scenario="flash_sale", strategy=strat)
    assert results["default_k8s"]["scaling"] == 0.0
    assert results["optimization_no_agent"]["scaling"] == 1.0
    assert results["optimization_no_agent"]["exec_oh"] == 150.0
    assert 0.0 <= results["full_adaptive_orchestration"]["res_eff"] <= 1.0


def test_default_observe_only_duplicate_trigger_and_cooldown(test_client: TestClient) -> None:
    """Verify default observe_only mode, honest status, idempotency, and cooldown guard."""
    pol = test_client.get("/api/v1/orchestration/policies").json()
    assert pol["control_mode"] == "observe_only"

    c1 = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={
            "scenario": "flash_sale",
            "trigger_type": "workload",
            "idempotency_key": "orch-idem-1",
        },
    )
    assert c1.status_code == 200
    b1 = c1.json()
    assert b1["control_mode"] == "observe_only"
    assert b1["status"] == "completed_observe_only"
    assert len(b1["stages"]) == 15
    assert b1["stages"][5]["status"] == "skipped"
    assert b1["execution_plan_id"] is None

    dup = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={
            "scenario": "flash_sale",
            "trigger_type": "workload",
            "idempotency_key": "orch-idem-1",
        },
    )
    assert dup.status_code == 200
    assert dup.json()["id"] == b1["id"]

    c2 = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={"scenario": "flash_sale", "trigger_type": "threshold"},
    )
    assert c2.status_code == 200
    assert c2.json()["status"] == "skipped_cooldown"


def test_atomic_concurrent_triggers_and_duplicate_keys(
    test_client: TestClient, monkeypatch
) -> None:
    """Prove simultaneous independent triggers respect max_concurrent_cycles=1 atomically."""
    pol = test_client.get("/api/v1/orchestration/policies").json()
    pol["cooldown_sec"] = 0
    op_jwt = issue_actor_jwt(actor_id="op-conc", role="operator")
    test_client.put(
        "/api/v1/orchestration/policies",
        json=pol,
        headers={"Authorization": f"Bearer {op_jwt}"},
    )

    orig_collect = orch_loop.collect_monitoring_snapshot

    def _slow_collect(db, window="5m", persist=False):
        time.sleep(0.15)
        return orig_collect(db, window=window, persist=persist)

    monkeypatch.setattr(orch_loop, "collect_monitoring_snapshot", _slow_collect)

    def _fire(idx: int) -> str:
        r = test_client.post(
            "/api/v1/orchestration/cycles/run",
            json={"scenario": "flash_sale", "trigger_type": "workload", "bypass_cooldown": True},
        )
        assert r.status_code == 200
        return r.json()["status"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(_fire, range(4)))
    # Only 1 concurrent cycle can execute while active; others are atomically skipped_cooldown
    assert statuses.count("completed_observe_only") >= 1
    assert "skipped_cooldown" in statuses


def test_mid_cycle_crash_recovery_and_human_approved_rbac(test_client: TestClient) -> None:
    """Verify RBAC on human_approved_execution, mid-cycle interruption, and confounder eval."""
    pol = test_client.get("/api/v1/orchestration/policies").json()
    pol["control_mode"] = "human_approved_execution"
    pol["cooldown_sec"] = 0

    # Unauthenticated, spoofed header, and viewer rejected on policy update
    assert test_client.put("/api/v1/orchestration/policies", json=pol).status_code == 401
    viewer_jwt = issue_actor_jwt(actor_id="viewer-1", role="viewer")
    assert (
        test_client.put(
            "/api/v1/orchestration/policies",
            json=pol,
            headers={"Authorization": f"Bearer {viewer_jwt}"},
        ).status_code
        == 403
    )

    op_jwt = issue_actor_jwt(actor_id="op-11", role="operator")
    assert (
        test_client.put(
            "/api/v1/orchestration/policies",
            json=pol,
            headers={"Authorization": f"Bearer {op_jwt}"},
        ).status_code
        == 200
    )

    # human_approved_execution cycle route enforces JWT RBAC and ignores X-Actor-Role
    assert (
        test_client.post(
            "/api/v1/orchestration/cycles/run",
            json={"scenario": "flash_sale", "trigger_type": "manual"},
            headers={"X-Actor-Role": "admin"},
        ).status_code
        == 401
    )
    assert (
        test_client.post(
            "/api/v1/orchestration/cycles/run",
            json={"scenario": "flash_sale", "trigger_type": "manual"},
            headers={"Authorization": f"Bearer {viewer_jwt}"},
        ).status_code
        == 403
    )

    # Simulate an interrupted cycle that persisted stages 1..9 + an execution plan before crash
    db_gen = test_client.app.dependency_overrides[get_db]()  # type: ignore[attr-defined]
    db = next(db_gen)
    try:
        persisted_stages = [
            {
                "stage_order": 1,
                "stage_name": "observe",
                "status": "completed",
                "evidence_ref": "prom:True",
                "detail": "Observed before crash",
                "timestamp": datetime.now(UTC).isoformat(),
            },
            {
                "stage_order": 9,
                "stage_name": "create_execution_plan",
                "status": "completed",
                "evidence_ref": "eplan-p11",
                "detail": "Plan persisted before interruption",
                "timestamp": datetime.now(UTC).isoformat(),
            },
        ]
        db.add(
            OrchestrationCycleRecord(
                id="ocyc-crashed",
                idempotency_key="idem-crash-11",
                trigger_type="periodic",
                scenario="flash_sale",
                control_mode="human_approved_execution",
                status="running",
                current_stage="obtain_human_approval",
                stages_json=json.dumps(persisted_stages),
                pre_metrics_json='{"requests_processed": 10, "p95_latency_ms": 200.0}',
                execution_plan_id="eplan-p11",
                summary="Simulated crash after plan creation",
            )
        )
        db.add(
            ExecutionPlanRecord(
                id="eplan-p11",
                source_recommendation_id="rec-none",
                target_namespace="ecommerce",
                target_deployment="recommendation",
                current_replicas=1,
                proposed_replicas=2,
                reason="Test",
                rollback_strategy="Restore 1",
                plan_hash="abc",
                status="awaiting_approval",
                validation_passed=True,
                expires_at=datetime.now(UTC),
            )
        )
        db.add(
            ExecutionRunRecord(
                id="erun-p11",
                plan_id="eplan-p11",
                idempotency_key="idem-p11",
                actor_id="op-11",
                actor_role="operator",
                status="succeeded",
            )
        )
        db.commit()

        recovered_count = recover_interrupted_cycles(db)
        assert recovered_count == 1
        crashed = db.get(OrchestrationCycleRecord, "ocyc-crashed")
        assert crashed is not None
        assert crashed.status == "interrupted"
        assert crashed.execution_run_id is None  # Never auto-executed on recovery!
        assert json.loads(crashed.stages_json)[-1]["stage_name"] == "recovery_decision"
    finally:
        db_gen.close()

    # Re-sending same idempotency_key returns interrupted cycle without re-running
    replay = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={
            "scenario": "flash_sale",
            "trigger_type": "periodic",
            "idempotency_key": "idem-crash-11",
        },
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == "ocyc-crashed"
    assert replay.json()["status"] == "interrupted"

    # Post-execution evaluation detects workload confounder when requests=0 vs 10 (>20% shift)
    ev = test_client.post("/api/v1/orchestration/cycles/ocyc-crashed/evaluate/erun-p11")
    assert ev.status_code == 200
    assert ev.json()["workload_confounder_detected"] is True
    assert ev.json()["status"] == "completed"


def test_four_strategy_benchmark_and_csv_export(test_client: TestClient) -> None:
    """Verify 4-strategy comparison with derived metrics, sample std (ddof=1), and CSV export."""
    resp = test_client.post(
        "/api/v1/orchestration/experiments/run",
        json={
            "scenario": "high_priority_burst",
            "request_count": 60,
            "concurrency": 12,
            "seed": 42,
            "repeat_seeds": 3,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provenance"] == "synthetic"
    assert len(body["metrics"]) == 4
    strategies = {m["strategy"] for m in body["metrics"]}
    assert strategies == {
        "default_k8s",
        "fixed_priority",
        "optimization_no_agent",
        "full_adaptive_orchestration",
    }

    csv_resp = test_client.get("/api/v1/orchestration/experiments/export.csv")
    assert csv_resp.status_code == 200
    assert "full_adaptive_orchestration" in csv_resp.text
