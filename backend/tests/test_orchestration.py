"""Unit, stability, failure-recovery, RBAC & benchmark tests for Phase 11."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.core.auth import issue_actor_jwt
from app.core.database import get_db
from app.models.execution import ExecutionPlanRecord, ExecutionRunRecord
from app.models.orchestration import OrchestrationCycleRecord


def test_default_observe_only_duplicate_trigger_and_cooldown(test_client: TestClient) -> None:
    """Verify default observe_only mode, idempotency deduplication, and cooldown guard."""
    pol = test_client.get("/api/v1/orchestration/policies").json()
    assert pol["control_mode"] == "observe_only"

    # 1. Observe-only cycle completes 15 stages with zero mutations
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
    assert b1["status"] == "completed"
    assert len(b1["stages"]) == 15
    assert b1["execution_plan_id"] is None

    # 2. Duplicate trigger with same idempotency_key reuses cycle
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

    # 3. Immediate second trigger without bypass_cooldown is skipped by cooldown guard
    c2 = test_client.post(
        "/api/v1/orchestration/cycles/run",
        json={"scenario": "flash_sale", "trigger_type": "threshold"},
    )
    assert c2.status_code == 200
    assert c2.json()["status"] == "skipped_cooldown"


def test_policy_rbac_interrupted_recovery_and_confounder(test_client: TestClient) -> None:
    """Verify RBAC on control_mode, crash recovery, recommendation_only & post-eval."""
    pol = test_client.get("/api/v1/orchestration/policies").json()
    pol["control_mode"] = "recommendation_only"
    pol["cooldown_sec"] = 0

    # Unauthenticated / viewer cannot change orchestration mode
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
    upd = test_client.put(
        "/api/v1/orchestration/policies",
        json=pol,
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert upd.status_code == 200
    assert upd.json()["control_mode"] == "recommendation_only"

    # Seed an interrupted 'running' cycle and verify overview recovers it safely
    db_gen = test_client.app.dependency_overrides[get_db]()  # type: ignore[attr-defined]
    db = next(db_gen)
    try:
        db.add(
            OrchestrationCycleRecord(
                id="ocyc-crashed",
                trigger_type="periodic",
                scenario="flash_sale",
                control_mode="recommendation_only",
                status="running",
                current_stage="run_optimization",
                pre_metrics_json='{"requests_processed": 10, "p95_latency_ms": 200.0}',
                summary="Simulated crash mid-cycle",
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
                status="succeeded",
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
    finally:
        db_gen.close()

    ov = test_client.get("/api/v1/orchestration/overview").json()
    assert ov["interrupted_recovered"] >= 1
    crashed = next(c for c in ov["cycles"] if c["id"] == "ocyc-crashed")
    assert crashed["status"] == "interrupted"

    # Post-execution evaluation detects workload confounder when requests=0 vs 10 (>20% shift)
    ev = test_client.post("/api/v1/orchestration/cycles/ocyc-crashed/evaluate/erun-p11")
    assert ev.status_code == 200
    assert ev.json()["workload_confounder_detected"] is True
    assert ev.json()["status"] == "completed"


def test_four_strategy_benchmark_and_csv_export(test_client: TestClient) -> None:
    """Verify 4-strategy comparison across seeded runs and CSV export."""
    resp = test_client.post(
        "/api/v1/orchestration/experiments/run",
        json={
            "scenario": "high_priority_burst",
            "request_count": 60,
            "concurrency": 12,
            "seed": 42,
            "repeat_seeds": 2,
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
