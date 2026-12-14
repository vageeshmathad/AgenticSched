"""Comprehensive unit, RBAC security, negative guardrail & live Kind tests for Phase 10."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedActor, issue_actor_jwt
from app.core.database import SessionLocal, get_db
from app.execution import service as exec_svc
from app.execution.k8s_client import (
    ClusterCapacityState,
    DeploymentLiveState,
    ScaleOperationResult,
    default_k8s_client,
)
from app.models.agent import AgentDecisionRecord, AgentRecommendationRecord
from app.models.execution import ExecutionPlanRecord
from app.schemas.execution import ExecutionPlanCreateIn, ExecutionReviewIn, ExecutionStartIn


class _FakeK8sClient:
    """Isolated mocked Kubernetes client for unit & failure-mode tests."""

    def __init__(self, *, replicas: int = 1, rollout_ok: bool = True) -> None:
        self.replicas = replicas
        self.rollout_ok = rollout_ok
        self.scale_calls = 0

    def get_cluster_capacity(self, namespace: str) -> ClusterCapacityState:
        return ClusterCapacityState(
            reachable=True,
            allocatable_cpu_cores=16.0,
            allocatable_mem_mib=32768.0,
            requested_cpu_cores=2.0,
            requested_mem_mib=2048.0,
        )

    def get_deployment_state(self, namespace: str, name: str) -> DeploymentLiveState:
        return DeploymentLiveState(
            namespace=namespace,
            name=name,
            desired_replicas=self.replicas,
            available_replicas=self.replicas,
            ready_replicas=self.replicas,
            generation=2,
            observed_generation=2,
            revision="2",
            resource_version="rv-100",
            cpu_request_cores_per_pod=0.05,
            mem_request_mib_per_pod=64.0,
        )

    def scale_deployment(
        self,
        *,
        namespace: str,
        name: str,
        target_replicas: int,
        expected_resource_version: str | None = None,
        rollout_timeout_sec: int = 45,
    ) -> ScaleOperationResult:
        self.scale_calls += 1
        if not self.rollout_ok:
            return ScaleOperationResult(
                success=False,
                namespace=namespace,
                deployment=name,
                previous_replicas=self.replicas,
                target_replicas=target_replicas,
                resource_version="rv-101",
                rollout_confirmed=False,
                error_message="Rollout confirmation timed out.",
            )
        prev = self.replicas
        self.replicas = target_replicas
        return ScaleOperationResult(
            success=True,
            namespace=namespace,
            deployment=name,
            previous_replicas=prev,
            target_replicas=target_replicas,
            resource_version="rv-101",
            rollout_confirmed=True,
            live_state=self.get_deployment_state(namespace, name),
            k8s_response={"patched_replicas": target_replicas, "resource_version": "rv-101"},
        )


def _seed_recommendation(
    *,
    status: str = "approved",
    feasible: bool = True,
    validation_passed: bool = True,
    expired: bool = False,
    assumed_current: int = 1,
    rec_id: str = "rec-test-10",
    client: TestClient | None = None,
) -> str:
    if client is not None and get_db in client.app.dependency_overrides:  # type: ignore[attr-defined]
        gen = client.app.dependency_overrides[get_db]()  # type: ignore[attr-defined]
        db = next(gen)
        close_gen = gen
    else:
        db = SessionLocal()
        close_gen = None
    try:
        if db.get(AgentDecisionRecord, "dec-test-10") is None:
            db.add(
                AgentDecisionRecord(
                    id="dec-test-10",
                    trigger="manual_operator",
                    scenario="flash_sale",
                    decision_mode="deterministic_fallback",
                    status="completed",
                    situation_type="flash_sale_spike",
                    confidence_level="moderate_evidence",
                )
            )
        existing = db.get(AgentRecommendationRecord, rec_id)
        if existing:
            db.delete(existing)
            db.commit()
        exp = datetime.now(UTC) + (timedelta(minutes=-5) if expired else timedelta(minutes=20))
        db.add(
            AgentRecommendationRecord(
                id=rec_id,
                decision_id="dec-test-10",
                status=status,
                action_type="scale_service",
                optimization_run_id="opt-test-10",
                feasible=feasible,
                validation_passed=validation_passed,
                confidence_level="moderate_evidence",
                checkout_latency_ms=180.0,
                expected_delta_json=json.dumps(
                    {
                        "service_changes": [
                            {
                                "service": "recommendation",
                                "current_replicas": assumed_current,
                                "recommended_replicas": 2,
                            }
                        ]
                    }
                ),
                rationale="Scale recommendation to 2 replicas.",
                expires_at=exp,
            )
        )
        db.commit()
    finally:
        if close_gen is not None:
            close_gen.close()
        else:
            db.close()
    return rec_id


def test_rbac_spoofing_viewer_and_arbitrary_command_blocked(test_client: TestClient) -> None:
    """Negative tests 4, 5, 6, 7: RBAC, header spoofing, unlisted target & extra fields."""
    rec_id = _seed_recommendation(rec_id="rec-rbac-1", client=test_client)

    # 5. Client cannot spoof operator role via X-Actor-Role without valid JWT
    spoof = test_client.post(
        "/api/v1/execution/plans",
        json={
            "recommendation_id": rec_id,
            "target_namespace": "ecommerce",
            "target_deployment": "recommendation",
            "proposed_replicas": 2,
        },
        headers={"X-Actor-Role": "admin"},
    )
    assert spoof.status_code == 401

    # 4. Viewer JWT cannot create/approve/execute
    viewer_jwt = issue_actor_jwt(actor_id="viewer-1", role="viewer")
    viewer_resp = test_client.post(
        "/api/v1/execution/plans",
        json={
            "recommendation_id": rec_id,
            "target_namespace": "ecommerce",
            "target_deployment": "recommendation",
            "proposed_replicas": 2,
        },
        headers={"Authorization": f"Bearer {viewer_jwt}"},
    )
    assert viewer_resp.status_code == 403

    # 7. Arbitrary command / extra fields rejected (extra="forbid")
    op_jwt = issue_actor_jwt(actor_id="op-1", role="operator")
    arb = test_client.post(
        "/api/v1/execution/plans",
        json={
            "recommendation_id": rec_id,
            "target_namespace": "ecommerce",
            "target_deployment": "recommendation",
            "kubectl_cmd": "kubectl delete ns ecommerce",
        },
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert arb.status_code == 422

    # 6. Unlisted deployment (redis) blocked
    unlisted = test_client.post(
        "/api/v1/execution/plans",
        json={
            "recommendation_id": rec_id,
            "target_namespace": "ecommerce",
            "target_deployment": "redis",
            "proposed_replicas": 2,
        },
        headers={"Authorization": f"Bearer {op_jwt}"},
    )
    assert unlisted.status_code == 403


def test_execution_guardrails_mocked_k8s(test_client: TestClient) -> None:
    """Negative tests 1, 2, 3, 8, 9, 10 + idempotency & rollback (Mocked K8s)."""
    actor = AuthenticatedActor(actor_id="op-audit", role="operator")
    fake_k8s = _FakeK8sClient(replicas=1, rollout_ok=True)
    db_gen = test_client.app.dependency_overrides[get_db]()  # type: ignore[attr-defined]
    db = next(db_gen)
    try:
        # 9. Stale/expired recommendation rejected
        stale_rec = _seed_recommendation(expired=True, rec_id="rec-stale-1", client=test_client)
        with pytest.raises(Exception, match="expired"):
            exec_svc.create_execution_plan(
                db,
                ExecutionPlanCreateIn(
                    recommendation_id=stale_rec,
                    target_namespace="ecommerce",
                    target_deployment="recommendation",
                    proposed_replicas=2,
                ),
                actor,
                k8s_client=fake_k8s,  # type: ignore[arg-type]
            )

        # Create valid plan from approved recommendation
        rec_id = _seed_recommendation(rec_id="rec-valid-1", client=test_client)
        plan = exec_svc.create_execution_plan(
            db,
            ExecutionPlanCreateIn(
                recommendation_id=rec_id,
                target_namespace="ecommerce",
                target_deployment="recommendation",
                proposed_replicas=2,
            ),
            actor,
            k8s_client=fake_k8s,  # type: ignore[arg-type]
        )
        assert plan.validation_passed is True
        assert plan.status == "awaiting_approval"

        # 1. Unapproved plan cannot execute
        with pytest.raises(Exception, match="approved"):
            exec_svc.execute_approved_plan(
                db, plan.id, ExecutionStartIn(), actor, k8s_client=fake_k8s  # type: ignore[arg-type]
            )

        # Approve plan
        approved = exec_svc.review_execution_plan(
            db, plan.id, "approve", ExecutionReviewIn(comment="OK"), actor
        )
        assert approved.status == "approved"

        # 3. Modifying plan after approval invalidates approval
        db_plan = db.get(ExecutionPlanRecord, plan.id)
        assert db_plan is not None
        db_plan.proposed_replicas = 4
        db.commit()
        with pytest.raises(Exception, match="invalidated"):
            exec_svc.execute_approved_plan(
                db, plan.id, ExecutionStartIn(), actor, k8s_client=fake_k8s  # type: ignore[arg-type]
            )

        # 2. Expired plan cannot execute
        rec_id2 = _seed_recommendation(rec_id="rec-valid-2", client=test_client)
        plan2 = exec_svc.create_execution_plan(
            db,
            ExecutionPlanCreateIn(
                recommendation_id=rec_id2,
                target_namespace="ecommerce",
                target_deployment="recommendation",
                proposed_replicas=2,
            ),
            actor,
            k8s_client=fake_k8s,  # type: ignore[arg-type]
        )
        exec_svc.review_execution_plan(db, plan2.id, "approve", ExecutionReviewIn(), actor)
        db_p2 = db.get(ExecutionPlanRecord, plan2.id)
        assert db_p2 is not None
        db_p2.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
        with pytest.raises(Exception, match="expired"):
            exec_svc.execute_approved_plan(
                db, plan2.id, ExecutionStartIn(), actor, k8s_client=fake_k8s  # type: ignore[arg-type]
            )

        # 8. Failed rollout cannot be reported as succeeded
        failing_k8s = _FakeK8sClient(replicas=1, rollout_ok=False)
        rec_id3 = _seed_recommendation(rec_id="rec-valid-3", client=test_client)
        plan3 = exec_svc.create_execution_plan(
            db,
            ExecutionPlanCreateIn(
                recommendation_id=rec_id3,
                target_namespace="ecommerce",
                target_deployment="recommendation",
                proposed_replicas=2,
            ),
            actor,
            k8s_client=failing_k8s,  # type: ignore[arg-type]
        )
        exec_svc.review_execution_plan(db, plan3.id, "approve", ExecutionReviewIn(), actor)
        run_fail = exec_svc.execute_approved_plan(
            db,
            plan3.id,
            ExecutionStartIn(idempotency_key="idem-fail-1"),
            actor,
            k8s_client=failing_k8s,  # type: ignore[arg-type]
        )
        assert run_fail.status == "failed"

        # Successful mocked execution + idempotency + rollback
        ok_k8s = _FakeK8sClient(replicas=1, rollout_ok=True)
        rec_id4 = _seed_recommendation(rec_id="rec-valid-4", client=test_client)
        plan4 = exec_svc.create_execution_plan(
            db,
            ExecutionPlanCreateIn(
                recommendation_id=rec_id4,
                target_namespace="ecommerce",
                target_deployment="recommendation",
                proposed_replicas=2,
            ),
            actor,
            k8s_client=ok_k8s,  # type: ignore[arg-type]
        )
        exec_svc.review_execution_plan(db, plan4.id, "approve", ExecutionReviewIn(), actor)
        run_ok = exec_svc.execute_approved_plan(
            db,
            plan4.id,
            ExecutionStartIn(idempotency_key="idem-ok-1"),
            actor,
            k8s_client=ok_k8s,  # type: ignore[arg-type]
        )
        assert run_ok.status == "succeeded"
        assert ok_k8s.replicas == 2

        # Duplicate idempotency key returns existing run without scaling again
        dup_run = exec_svc.execute_approved_plan(
            db,
            plan4.id,
            ExecutionStartIn(idempotency_key="idem-ok-1"),
            actor,
            k8s_client=ok_k8s,  # type: ignore[arg-type]
        )
        assert dup_run.id == run_ok.id
        assert ok_k8s.scale_calls == 1

        # Rollback 2 -> 1
        rb = exec_svc.propose_rollback(
            db,
            run_ok.id,
            exec_svc.RollbackProposeIn(reason="Restore baseline replicas"),
            actor,
            k8s_client=ok_k8s,  # type: ignore[arg-type]
        )
        rb_done = exec_svc.review_and_execute_rollback(
            db,
            rb.id,
            "approve",
            ExecutionReviewIn(comment="Approved rollback"),
            actor,
            k8s_client=ok_k8s,  # type: ignore[arg-type]
        )
        assert rb_done.status == "succeeded"
        assert ok_k8s.replicas == 1
    finally:
        db_gen.close()


def _kind_available() -> bool:
    cap = default_k8s_client.get_cluster_capacity("ecommerce")
    return cap.reachable


@pytest.mark.skipif(not _kind_available(), reason="Kind cluster ecommerce namespace unreachable")
def test_live_kind_controlled_scale_and_rollback(test_client: TestClient) -> None:
    """Live Kind test: scale ecommerce/recommendation 1 -> 2, verify pods, rollback -> 1."""
    op_jwt = issue_actor_jwt(actor_id="op-live", role="operator")
    headers = {"Authorization": f"Bearer {op_jwt}"}

    before = default_k8s_client.get_deployment_state("ecommerce", "recommendation")
    rec_id = _seed_recommendation(
        assumed_current=before.desired_replicas, rec_id="rec-live-k8s", client=test_client
    )

    plan_resp = test_client.post(
        "/api/v1/execution/plans",
        json={
            "recommendation_id": rec_id,
            "target_namespace": "ecommerce",
            "target_deployment": "recommendation",
            "proposed_replicas": before.desired_replicas + 1,
        },
        headers=headers,
    )
    assert plan_resp.status_code == 200
    plan = plan_resp.json()
    assert plan["validation_passed"] is True

    app_resp = test_client.post(
        f"/api/v1/execution/plans/{plan['id']}/approve",
        json={"comment": "Live Kind scale up verification"},
        headers=headers,
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"

    exec_resp = test_client.post(
        f"/api/v1/execution/plans/{plan['id']}/execute",
        json={"idempotency_key": f"live-{plan['id']}"},
        headers=headers,
    )
    assert exec_resp.status_code == 200
    run = exec_resp.json()
    assert run["status"] == "succeeded"

    after_up = default_k8s_client.get_deployment_state("ecommerce", "recommendation")
    assert after_up.available_replicas == before.desired_replicas + 1

    # Propose & execute rollback back to original replica count
    rb_prop = test_client.post(
        f"/api/v1/execution/runs/{run['id']}/rollback",
        json={"reason": "Restore baseline replica count after live verification"},
        headers=headers,
    )
    assert rb_prop.status_code == 200
    rb_id = rb_prop.json()["id"]

    rb_exec = test_client.post(
        f"/api/v1/execution/rollbacks/{rb_id}/approve",
        json={"comment": "Approved live rollback"},
        headers=headers,
    )
    assert rb_exec.status_code == 200
    assert rb_exec.json()["status"] == "succeeded"

    after_rb = default_k8s_client.get_deployment_state("ecommerce", "recommendation")
    assert after_rb.available_replicas == before.desired_replicas
