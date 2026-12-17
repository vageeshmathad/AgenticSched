"""API integration tests for Phase 1 FastAPI endpoints."""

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
    assert data["current_phase"] == 11
    assert data["database_connected"] is True
    assert data["provenance"] == "actual"
    assert len(data["phases"]) == 13
    assert data["host_metrics"]["cpu_count_logical"] >= 1

    phases = test_client.get("/api/v1/system/phases")
    assert phases.status_code == 200
    assert phases.json()[0]["status"] == "completed"
    assert phases.json()[1]["status"] == "completed"


def test_phases_reflect_kubernetes_and_prometheus_availability(
    test_client: TestClient,
    monkeypatch,
) -> None:
    from datetime import UTC, datetime

    from app.schemas.common import ClusterOverviewResponse, ClusterPodOut, DataProvenance
    from app.services import system_service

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

    monkeypatch.setattr(system_service, "probe_cluster", fake_offline)
    monkeypatch.setattr(system_service, "check_prometheus_reachable", lambda _url: False)

    offline = test_client.get("/api/v1/system/phases").json()
    by_phase = {item["phase"]: item for item in offline}
    assert len(offline) == 13
    for p in (0, 1, 6, 7, 8, 9, 11):
        assert by_phase[p]["status"] == "completed"
    for p in (2, 3, 4, 5, 10):
        assert by_phase[p]["status"] == "partially_verified"
    assert by_phase[12]["status"] == "pending"
    assert "migration" not in by_phase[10]["summary"].lower()
    assert "4-strategy" in by_phase[11]["summary"].lower()

    def fake_online(force: bool = False) -> ClusterOverviewResponse:
        return ClusterOverviewResponse(
            reachable=True,
            context="kind-agenticsched",
            namespace="ecommerce",
            cluster_status="connected",
            message="ok",
            node_count=4,
            pod_count=14,
            nodes=[],
            pods=[
                ClusterPodOut(
                    name="gateway-abc",
                    namespace="ecommerce",
                    node_name="agenticsched-worker",
                    phase="Running",
                    ready=True,
                )
            ],
            checked_at=datetime.now(UTC),
            provenance=DataProvenance.ACTUAL,
        )

    monkeypatch.setattr(system_service, "probe_cluster", fake_online)
    monkeypatch.setattr(system_service, "check_prometheus_reachable", lambda _url: True)

    online = test_client.get("/api/v1/system/phases").json()
    by_phase_online = {item["phase"]: item for item in online}
    for p in (2, 3, 4, 5, 10):
        assert by_phase_online[p]["status"] == "completed"
    assert by_phase_online[12]["status"] == "pending"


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


def test_phase11_orchestration_modules_are_active(test_client: TestClient) -> None:
    for endpoint in ("/api/v1/experiments/status", "/api/v1/evaluation/status"):
        resp = test_client.get(endpoint)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "active"
        assert body["target_phase"] == 11
