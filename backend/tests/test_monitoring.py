"""Unit and live integration tests for Phase 4 Monitoring and Observability."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.monitoring.collector import collect_monitoring_snapshot
from app.monitoring.prometheus_client import PrometheusClient, safe_float


def test_safe_float_handles_nan_inf_and_invalid() -> None:
    assert safe_float("12.34") == 12.34
    assert safe_float("0") == 0.0
    assert safe_float("NaN") is None
    assert safe_float("+Inf") is None
    assert safe_float(None) is None
    assert safe_float("not-a-number") is None


def test_offline_prometheus_reports_unavailable_without_fabricating_zeros(
    test_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_targets(self):
        raise ConnectionError("Prometheus down")

    monkeypatch.setattr(PrometheusClient, "get_targets", _fail_targets)
    monkeypatch.setattr(PrometheusClient, "is_ready", lambda self: False)

    status_resp = test_client.get("/api/v1/monitoring/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "active"
    assert status_resp.json()["data_provenance"] == "unavailable"

    ov = test_client.get("/api/v1/monitoring/overview?window=5m")
    assert ov.status_code == 200
    body = ov.json()
    assert body["provenance"] == "unavailable"
    assert body["freshness"]["prometheus_reachable"] is False
    assert body["cluster_cpu_percent"] is None
    assert body["cluster_summary"]["throughput_rps"] is None
    assert any(a["title"] == "Prometheus unreachable" for a in body["alerts"])


def test_mocked_prometheus_collect_persists_and_serves_all_endpoints(
    test_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now_iso = datetime.now(UTC).isoformat()

    class StubProm(PrometheusClient):
        def is_ready(self) -> bool:
            return True

        def get_targets(self):
            return [
                {
                    "labels": {"job": "node-exporter", "instance": "172.18.0.8:9100"},
                    "health": "up",
                    "lastScrape": now_iso,
                    "scrapeInterval": "10s",
                },
                {
                    "labels": {"job": "ecommerce-services", "instance": "10.244.1.2:8000"},
                    "health": "up",
                    "lastScrape": now_iso,
                    "scrapeInterval": "10s",
                },
            ]

        def instant_query(self, promql: str):
            if "node_cpu_seconds_total" in promql:
                return [{"metric": {"node": "agenticsched-worker"}, "value": [1, "19.5"]}]
            if "node_memory_MemTotal_bytes)" in promql:
                return [{"metric": {"node": "agenticsched-worker"}, "value": [1, "32.0"]}]
            if "node_memory_MemTotal_bytes /" in promql:
                return [{"metric": {"node": "agenticsched-worker"}, "value": [1, "16000"]}]
            if "node_memory_MemAvailable_bytes /" in promql:
                return [{"metric": {"node": "agenticsched-worker"}, "value": [1, "10880"]}]
            if 'ecommerce_http_requests_total{service="gateway"}' in promql:
                if "status_code" not in promql:
                    if "rate(" in promql:
                        return [{"metric": {}, "value": [1, "6.5"]}]
                    return [{"metric": {}, "value": [1, "120"]}]
                return []
            if "ecommerce_http_requests_total" in promql and "status_code" not in promql:
                if "rate(" in promql:
                    return [{"metric": {"service": "gateway"}, "value": [1, "6.5"]}]
                return [{"metric": {"service": "gateway"}, "value": [1, "120"]}]
            if "ecommerce_downstream_requests_total" in promql and "status_code" not in promql:
                return [
                    {
                        "metric": {"source_service": "gateway", "target_service": "cart"},
                        "value": [1, "24"],
                    }
                ]
            return []

        def range_query(self, promql: str, start, end, step: str = "15s"):
            return [{"metric": {}, "values": [[datetime.now(UTC).timestamp(), "21.0"]]}]

    monkeypatch.setattr("app.monitoring.service.PrometheusClient", StubProm)
    monkeypatch.setattr("app.monitoring.collector.PrometheusClient", StubProm)

    collected = test_client.post("/api/v1/monitoring/collect?window=5m")
    assert collected.status_code == 200
    data = collected.json()
    assert data["provenance"] == "actual"
    assert data["freshness"]["targets_up"] == 2
    assert data["cluster_cpu_percent"] == 19.5
    assert data["cluster_summary"]["total_requests"] == 120.0
    assert data["cluster_summary"]["error_count"] == 0.0
    assert data["cluster_summary"]["error_rate"] == 0.0
    assert len(data["service_edges"]) == 1

    for path in (
        "/api/v1/monitoring/nodes",
        "/api/v1/monitoring/pods",
        "/api/v1/monitoring/services",
        "/api/v1/monitoring/requests",
        "/api/v1/monitoring/latency",
        "/api/v1/monitoring/errors",
        "/api/v1/monitoring/chains",
        "/api/v1/monitoring/targets",
    ):
        r = test_client.get(path)
        assert r.status_code == 200

    hist = test_client.get("/api/v1/monitoring/history?window=15m")
    assert hist.status_code == 200
    assert len(hist.json()["persisted_snapshots"]) >= 1


@pytest.mark.skipif(
    not PrometheusClient().is_ready(),
    reason="Live Prometheus on 127.0.0.1:9090 is not reachable",
)
def test_live_prometheus_targets_and_real_metrics_collection(test_client: TestClient) -> None:
    # Verify live overview endpoint against real Prometheus + Kind cluster
    resp = test_client.post("/api/v1/monitoring/collect?window=5m")
    assert resp.status_code == 200
    body = resp.json()

    assert body["provenance"] == "actual"
    assert body["freshness"]["prometheus_reachable"] is True
    assert body["freshness"]["targets_up"] >= 30
    assert body["freshness"]["targets_down"] == 0

    assert len(body["nodes"]) == 4
    assert all(n["cpu_percent"] is not None for n in body["nodes"])
    assert all(n["memory_percent"] is not None for n in body["nodes"])

    assert len(body["pods"]) >= 14
    assert any(p["memory_mb"] is not None and p["memory_mb"] > 0 for p in body["pods"])

    assert body["cluster_summary"]["total_requests"] is not None
    assert body["cluster_summary"]["total_requests"] > 0
    assert len(body["service_edges"]) >= 5
    assert len(body["history"]) >= 1
    assert collect_monitoring_snapshot is not None
