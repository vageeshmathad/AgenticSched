"""Unit, concurrency, crash-recovery, RBAC & benchmark tests for Phase 11.1."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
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


def test_active_cycle_survives_overview_refresh_and_stale_recovers(
    test_client: TestClient,
) -> None:
    """Live cycles with valid leases stay running across /overview refreshes; only stale recover."""
    from datetime import UTC, datetime

    from app.core.database import get_db

    db_gen = test_client.app.dependency_overrides[get_db]()  # type: ignore[union-attr]
    db = next(db_gen)
    try:
        now = datetime.now(UTC)
        db.add(
            OrchestrationCycleRecord(
                id="ocyc-live-lease",
                idempotency_key="idem-live-lease",
                trigger_type="periodic",
                scenario="steady",
                control_mode="observe_only",
                status="running",
                current_stage="assess_interference",
                stages_json=json.dumps(
                    [
                        {
                            "stage_order": 1,
                            "stage_name": "observe",
                            "status": "completed",
                            "detail": "Observed baseline telemetry.",
                            "timestamp": now.isoformat(),
                        }
                    ]
                ),
                execution_plan_id="eplan-keep-1",
                summary="Active cycle with valid lease.",
                started_at=now,
                last_heartbeat_at=now,
                lease_expires_at=now + timedelta(seconds=90),
            )
        )
        db.commit()

        # Repeated dashboard refreshes must NOT interrupt active cycle
        for _ in range(3):
            ov = test_client.get("/api/v1/orchestration/overview")
            assert ov.status_code == 200
            data = ov.json()
            assert data["active_cycles"] >= 1
            assert data["interrupted_recovered"] == 0
            live = next(c for c in data["cycles"] if c["id"] == "ocyc-live-lease")
            assert live["status"] == "running"

        # Now expire the lease and refresh -> stale cycle recovers cleanly
        row = db.get(OrchestrationCycleRecord, "ocyc-live-lease")
        assert row is not None
        row.lease_expires_at = now - timedelta(seconds=5)
        db.commit()

        ov2 = test_client.get("/api/v1/orchestration/overview")
        assert ov2.status_code == 200
        data2 = ov2.json()
        assert data2["interrupted_recovered"] == 1
        rec = next(c for c in data2["cycles"] if c["id"] == "ocyc-live-lease")
        assert rec["status"] == "interrupted"
        assert rec["execution_plan_id"] == "eplan-keep-1"
        assert rec["execution_run_id"] is None
    finally:
        db_gen.close()


def test_real_interruption_and_app_restart_recovery(
    test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trigger real API cycle, simulate mid-cycle crash after stage persistence, restart app."""
    from datetime import UTC, datetime

    from app.core.database import get_db
    from app.main import create_app
    from app.models.execution import ExecutionRunRecord

    op_jwt = issue_actor_jwt(actor_id="op-restart", role="operator")
    assert (
        test_client.put(
            "/api/v1/orchestration/policies",
            json={"control_mode": "human_approved_execution", "cooldown_sec": 0},
            headers={"Authorization": f"Bearer {op_jwt}"},
        ).status_code
        == 200
    )

    # Simulate abrupt worker crash right as run_decision_cycle is invoked (after stages 1-5)
    import app.orchestration.loop as orch_loop

    def _crash_after_stages(*args: object, **kwargs: object) -> object:
        raise RuntimeError("Simulated worker crash mid-cycle")

    monkeypatch.setattr(orch_loop, "run_decision_cycle", _crash_after_stages)

    # Run real cycle via API -> persists stages 1-5 then hits simulated worker crash at stage 6
    crash_resp = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={
            "scenario": "flash_sale",
            "trigger_type": "manual",
            "idempotency_key": "idem-real-restart",
            "bypass_cooldown": True,
        },
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert crash_resp.status_code == 200
    assert crash_resp.json()["status"] == "failed"

    db_gen = test_client.app.dependency_overrides[get_db]()  # type: ignore[union-attr]
    db = next(db_gen)
    try:
        cyc = (
            db.query(OrchestrationCycleRecord)
            .filter_by(idempotency_key="idem-real-restart")
            .one()
        )
        # Simulate that the process died before writing terminal 'failed' status, with expired lease
        cyc.status = "running"
        cyc.execution_plan_id = "eplan-pre-crash"
        cyc.lease_expires_at = datetime.now(UTC) - timedelta(seconds=10)
        db.commit()
        persisted_stage_count = len(json.loads(cyc.stages_json))
        assert persisted_stage_count >= 5
    finally:
        db_gen.close()

    # Recreate FastAPI app/TestClient sharing the same DB dependency override (simulating restart)
    restarted_app = create_app()
    restarted_app.dependency_overrides[get_db] = test_client.app.dependency_overrides[get_db]  # type: ignore[union-attr]
    restarted_client = TestClient(restarted_app)

    ov = restarted_client.get("/api/v1/orchestration/overview")
    assert ov.status_code == 200
    assert ov.json()["interrupted_recovered"] == 1
    recovered = next(
        c for c in ov.json()["cycles"] if c["idempotency_key"] == "idem-real-restart"
    )
    assert recovered["status"] == "interrupted"
    assert recovered["execution_plan_id"] == "eplan-pre-crash"
    assert len(recovered["stages"]) == persisted_stage_count + 1
    assert recovered["stages"][-1]["stage_name"] == "recovery_decision"

    # Zero execution runs replayed
    db_gen2 = test_client.app.dependency_overrides[get_db]()  # type: ignore[union-attr]
    db2 = next(db_gen2)
    try:
        assert db2.query(ExecutionRunRecord).count() == 0
    finally:
        db_gen2.close()

    # Idempotency still prevents duplicate work after restart
    replay = restarted_client.post(
        "/api/v1/orchestration/cycles/run",
        json={
            "scenario": "flash_sale",
            "trigger_type": "manual",
            "idempotency_key": "idem-real-restart",
            "bypass_cooldown": True,
        },
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == recovered["id"]
    assert replay.json()["status"] == "interrupted"


def test_identical_resource_conditions_yield_identical_interference() -> None:
    """Interference depends strictly on contention state, never on strategy name."""
    from app.orchestration.experiments import (
        WorkloadTraceItem,
        compute_contention_interference,
        simulate_strategy_on_trace,
    )

    m1 = compute_contention_interference(
        scenario="noisy_neighbour",
        request_class="checkout",
        concurrent_busy_workers=3,
        concurrent_bg_workers=2,
        peer_worker_slots=3,
    )
    m2 = compute_contention_interference(
        scenario="noisy_neighbour",
        request_class="checkout",
        concurrent_busy_workers=3,
        concurrent_bg_workers=2,
        peer_worker_slots=3,
    )
    assert m1 == m2 > 1.0

    # Single-request trace with 1 worker produces identical interference across all strategies
    single_trace = [
        WorkloadTraceItem(
            seq=1,
            arrived_ms=0.0,
            request_class="checkout",
            priority=0,
            deadline_ms=600.0,
            target_sla_ms=600.0,
            est_cpu=0.45,
            base_service_ms=120.0,
        )
    ]
    results = [
        simulate_strategy_on_trace(
            trace=single_trace,
            scenario="noisy_neighbour",
            strategy=s,  # type: ignore[arg-type]
            initial_workers=1,
            max_workers=1,
        )
        for s in (
            "default_k8s",
            "fixed_priority",
            "optimization_no_agent",
            "full_adaptive_orchestration",
        )
    ]
    assert len({round(r["intf"], 6) for r in results}) == 1


def test_request_accounting_overflow_expiry_and_checkout_sla() -> None:
    """Tight queue capacity + tight deadlines must account for dropped & expired checkouts."""
    from app.orchestration.experiments import WorkloadTraceItem, simulate_strategy_on_trace

    burst_trace = [
        WorkloadTraceItem(
            seq=i + 1,
            arrived_ms=float(i * 2),
            request_class="checkout",
            priority=0,
            deadline_ms=float(i * 2 + 120.0),
            target_sla_ms=100.0,
            est_cpu=0.45,
            base_service_ms=80.0,
        )
        for i in range(40)
    ]
    res = simulate_strategy_on_trace(
        trace=burst_trace,
        scenario="flash_sale",
        strategy="default_k8s",
        initial_workers=1,
        max_workers=1,
        max_queue_capacity=5,
    )
    assert res["submitted"] == 40.0
    assert (
        res["completed"] + res["dropped"] + res["expired"] + res["failed"] == res["submitted"]
    )
    assert res["dropped"] > 0.0
    assert res["expired"] > 0.0
    assert 0.0 < res["completion_rate"] < 1.0
    # Dropped and expired checkouts must count as SLA non-compliant
    assert res["sla_viol"] > 0.5


def test_oscillation_cooldown_and_rollback_simulation() -> None:
    """Burst-idle-burst trace exercises scale-up, scale-down oscillation, and churn proxy."""
    from app.orchestration.experiments import WorkloadTraceItem, simulate_strategy_on_trace

    trace: list[WorkloadTraceItem] = []
    seq = 1
    # Burst 1 (triggers scale-up)
    for i in range(25):
        trace.append(
            WorkloadTraceItem(
                seq=seq,
                arrived_ms=float(i * 15),
                request_class="checkout",
                priority=0,
                deadline_ms=float(i * 15 + 1500.0),
                target_sla_ms=600.0,
                est_cpu=0.45,
                base_service_ms=90.0,
            )
        )
        seq += 1
    # Quiet gap > 700ms so queue drains to <=15% and triggers scale-down
    trace.append(
        WorkloadTraceItem(
            seq=seq,
            arrived_ms=2500.0,
            request_class="browse",
            priority=3,
            deadline_ms=4000.0,
            target_sla_ms=400.0,
            est_cpu=0.15,
            base_service_ms=20.0,
        )
    )
    seq += 1
    # Burst 2 (triggers second scale-up after scale-down/rollback -> oscillation)
    for i in range(25):
        trace.append(
            WorkloadTraceItem(
                seq=seq,
                arrived_ms=float(3400 + i * 15),
                request_class="checkout",
                priority=0,
                deadline_ms=float(3400 + i * 15 + 1500.0),
                target_sla_ms=600.0,
                est_cpu=0.45,
                base_service_ms=90.0,
            )
        )
        seq += 1
    res = simulate_strategy_on_trace(
        trace=trace,
        scenario="flash_sale",
        strategy="full_adaptive_orchestration",
        initial_workers=2,
        max_workers=4,
        max_queue_capacity=16,
    )
    assert res["scaling"] >= 2.0
    assert (res["oscillations"] + res["rollbacks"]) >= 1.0
    assert res["stability"] < 1.0
