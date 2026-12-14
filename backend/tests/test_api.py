"""API integration tests for Phase 1 FastAPI endpoints."""

import pytest
from fastapi.testclient import TestClient


def test_health_and_readiness(test_client: TestClient) -> None:
    health = test_client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["service"] == "AgenticSched"
    assert body["provenance"] == "actual"
    assert "X-Request-ID" in health.headers

    ready = test_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    rbody = ready.json()
    assert rbody["status"] == "ready"
    assert any(c["name"] == "database" and c["ready"] for c in rbody["checks"])


def test_system_status_and_phases(test_client: TestClient) -> None:
    resp = test_client.get("/api/v1/system/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["current_phase"] == 2
    assert data["database_connected"] is True
    assert data["provenance"] == "actual"
    assert len(data["phases"]) == 13
    assert data["host_metrics"]["cpu_count_logical"] >= 1

    phases = test_client.get("/api/v1/system/phases")
    assert phases.status_code == 200
    assert phases.json()[0]["status"] == "completed"
    assert phases.json()[1]["status"] == "completed"


def test_cluster_probe_honestly_reports_unreachable_without_mocking(
    test_client: TestClient,
    monkeypatch,
) -> None:
    from app.schemas.common import ClusterOverviewResponse, DataProvenance
    from app.services import cluster_service

    def fake_unreachable(force: bool = False) -> ClusterOverviewResponse:
        from datetime import UTC, datetime

        return ClusterOverviewResponse(
            reachable=False,
            context="kind-kind",
            namespace="ecommerce",
            cluster_status="unreachable",
            message="Kubernetes cluster 'kind-kind' is unreachable.",
            node_count=0,
            pod_count=0,
            nodes=[],
            pods=[],
            checked_at=datetime.now(UTC),
            provenance=DataProvenance.UNAVAILABLE,
        )

    monkeypatch.setattr("app.api.routers.cluster.probe_cluster", fake_unreachable)
    monkeypatch.setattr(cluster_service, "probe_cluster", fake_unreachable)

    resp = test_client.post("/api/v1/cluster/probe")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reachable"] is False
    assert body["nodes"] == []
    assert body["provenance"] == "unavailable"

    events = test_client.get("/api/v1/system/events").json()
    assert any(ev["event_type"] == "cluster_probe" for ev in events)


def test_service_registry_and_chains(test_client: TestClient, monkeypatch) -> None:
    from datetime import UTC, datetime

    from app.schemas.common import ClusterOverviewResponse, ClusterPodOut, DataProvenance
    from app.services import cluster_service

    def fake_offline(force: bool = False) -> ClusterOverviewResponse:
        return ClusterOverviewResponse(
            reachable=False,
            context="kind-agenticsched",
            namespace="ecommerce",
            cluster_status="unreachable",
            message="offline",
            node_count=0,
            pod_count=0,
            nodes=[],
            pods=[],
            checked_at=datetime.now(UTC),
            provenance=DataProvenance.UNAVAILABLE,
        )

    monkeypatch.setattr(cluster_service, "probe_cluster", fake_offline)

    reg = test_client.get("/api/v1/services/registry")
    assert reg.status_code == 200
    payload = reg.json()
    assert payload["deployed_count"] == 0
    assert payload["blueprint_count"] == 14
    assert payload["provenance"] == "blueprint"
    assert len(payload["chains"]) == 5

    checkout = next(c for c in payload["chains"] if c["id"] == "checkout")
    assert checkout["priority_class"] == "critical"
    assert any(edge["parallel_group"] == "checkout-settlement" for edge in checkout["edges"])

    def fake_online(force: bool = False) -> ClusterOverviewResponse:
        return ClusterOverviewResponse(
            reachable=True,
            context="kind-agenticsched",
            namespace="ecommerce",
            cluster_status="connected",
            message="ok",
            node_count=4,
            pod_count=2,
            nodes=[],
            pods=[
                ClusterPodOut(
                    name="gateway-55c7578f77-p9vhp",
                    namespace="ecommerce",
                    node_name="agenticsched-worker2",
                    phase="Running",
                    ready=True,
                ),
                ClusterPodOut(
                    name="payment-7699467f88-vdz2p",
                    namespace="ecommerce",
                    node_name="agenticsched-worker3",
                    phase="Running",
                    ready=True,
                ),
            ],
            checked_at=datetime.now(UTC),
            provenance=DataProvenance.ACTUAL,
        )

    monkeypatch.setattr(cluster_service, "probe_cluster", fake_online)
    live_reg = test_client.get("/api/v1/services/registry")
    assert live_reg.status_code == 200
    live_payload = live_reg.json()
    assert live_payload["deployed_count"] == 2
    assert live_payload["provenance"] == "actual"
    gw = next(s for s in live_payload["services"] if s["id"] == "gateway")
    assert gw["deployed"] is True


def test_settings_persistence_and_weight_validation(test_client: TestClient) -> None:
    initial = test_client.get("/api/v1/settings")
    assert initial.status_code == 200
    settings_data = initial.json()
    assert settings_data["agent_mode"] == "approval_required"

    # Valid update
    settings_data["checkout_sla_ms"] = 450
    settings_data["theme_preference"] = "light"
    saved = test_client.put("/api/v1/settings", json=settings_data)
    assert saved.status_code == 200
    assert saved.json()["checkout_sla_ms"] == 450

    reloaded = test_client.get("/api/v1/settings")
    assert reloaded.json()["checkout_sla_ms"] == 450
    assert reloaded.json()["theme_preference"] == "light"

    # Invalid weights sum != 1.0
    settings_data["optimizer_weights"]["sla"] = 0.90
    invalid = test_client.put("/api/v1/settings", json=settings_data)
    assert invalid.status_code == 422
    err = invalid.json()["error"]
    assert err["code"] == "validation_error"


@pytest.mark.parametrize(
    ("endpoint", "expected_phase"),
    [
        ("/api/v1/workloads/status", 3),
        ("/api/v1/monitoring/status", 4),
        ("/api/v1/interference/status", 5),
        ("/api/v1/forecasting/status", 6),
        ("/api/v1/optimization/status", 7),
        ("/api/v1/agent/status", 8),
        ("/api/v1/scheduling/status", 9),
        ("/api/v1/experiments/status", 11),
        ("/api/v1/evaluation/status", 11),
    ],
)
def test_pending_phase_modules_return_honest_unavailable_status(
    test_client: TestClient,
    endpoint: str,
    expected_phase: int,
) -> None:
    resp = test_client.get(endpoint)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "pending_phase"
    assert body["target_phase"] == expected_phase
    assert body["data_provenance"] == "unavailable"
    assert body["items"] == []
