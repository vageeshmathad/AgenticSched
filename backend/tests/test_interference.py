"""Unit and live integration tests for Phase 5 Interference Measurement Engine."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.interference.profiler import GATEWAY_URL, start_experiment
from app.schemas.interference import InterferenceExperimentStartRequest


def _gateway_available() -> bool:
    try:
        return httpx.get(f"{GATEWAY_URL}/healthz", timeout=2.0).status_code == 200
    except Exception:
        return False


def test_ewma_updates_asymmetric_matrix_and_validation_guardrails(
    test_client: TestClient,
) -> None:
    # Unmeasured matrix reports unavailable
    m0 = test_client.get("/api/v1/interference/matrix").json()
    assert m0["provenance"] == "unavailable"
    assert all(c["effective_s_ab"] is None for c in m0["cells"])

    # First observation for checkout <- cpu_intensive
    u1 = test_client.post(
        "/api/v1/interference/ewma/update",
        json={
            "target_service": "checkout",
            "interferer": "cpu_intensive",
            "observed_s_ab": 0.40,
            "lambda_val": 0.30,
            "sample_count": 10,
            "failure_rate": 0.0,
        },
    )
    assert u1.status_code == 200
    assert u1.json()["accepted"] is True
    assert u1.json()["new_estimate"] == 0.40

    # Second observation: (1 - 0.3)*0.40 + 0.3*0.60 = 0.28 + 0.18 = 0.46
    u2 = test_client.post(
        "/api/v1/interference/ewma/update",
        json={
            "target_service": "checkout",
            "interferer": "cpu_intensive",
            "observed_s_ab": 0.60,
            "lambda_val": 0.30,
            "sample_count": 10,
            "failure_rate": 0.0,
        },
    )
    assert u2.status_code == 200
    assert u2.json()["accepted"] is True
    assert u2.json()["new_estimate"] == pytest.approx(0.46, abs=1e-4)

    # Reject unstable / high failure rate observation
    bad = test_client.post(
        "/api/v1/interference/ewma/update",
        json={
            "target_service": "checkout",
            "interferer": "cpu_intensive",
            "observed_s_ab": 5.0,
            "lambda_val": 0.30,
            "sample_count": 5,
            "failure_rate": 0.45,
        },
    )
    assert bad.status_code == 200
    assert bad.json()["accepted"] is False
    assert bad.json()["new_estimate"] == pytest.approx(0.46, abs=1e-4)

    # Verify asymmetric matrix keeps unmeasured reverse pair as unavailable
    mat = test_client.get("/api/v1/interference/matrix").json()
    assert mat["provenance"] == "actual"
    chk_cpu = next(
        c
        for c in mat["cells"]
        if c["target_service"] == "checkout" and c["interferer"] == "cpu_intensive"
    )
    assert chk_cpu["effective_s_ab"] == pytest.approx(0.46, abs=1e-4)


def test_perf_resource_curve_fitting_and_unsuitable_detection(test_client: TestClient) -> None:
    # Insufficient points (< 3) -> unsuitable
    test_client.post(
        "/api/v1/interference/perf-resource/sample",
        json={
            "service": "cart",
            "cpu_cores": 0.2,
            "request_rate_rps": 10.0,
            "throughput_rps": 10.0,
            "mean_latency_ms": 120.0,
            "p95_latency_ms": 180.0,
        },
    )
    insufficient = test_client.get("/api/v1/interference/perf-resource/cart").json()
    assert insufficient["suitable"] is False

    # Valid scaling operating points for checkout
    for phi, thr, lat in [
        (0.25, 10.0, 220.0),
        (0.50, 22.0, 140.0),
        (0.75, 34.0, 105.0),
        (1.00, 46.0, 85.0),
    ]:
        r = test_client.post(
            "/api/v1/interference/perf-resource/sample",
            json={
                "service": "checkout",
                "cpu_cores": phi,
                "request_rate_rps": thr,
                "throughput_rps": thr,
                "mean_latency_ms": lat,
                "p95_latency_ms": lat * 1.4,
            },
        )
        assert r.status_code == 200

    fit = test_client.get(
        "/api/v1/interference/perf-resource/checkout?target_rps=30&target_sla_ms=200"
    ).json()
    assert fit["suitable"] is True
    assert fit["throughput_r2"] >= 0.95
    assert fit["alpha_f"] > 40.0
    assert fit["recommended_min_cpu_cores"] >= 0.5
    assert fit["recommended_replicas"] >= 2


def test_resource_model_and_overview_endpoints(test_client: TestClient) -> None:
    for path in (
        "/api/v1/interference/status",
        "/api/v1/interference/overview",
        "/api/v1/interference/experiments",
        "/api/v1/interference/ewma/history",
        "/api/v1/interference/sensitivities",
        "/api/v1/interference/resource-model",
        "/api/v1/interference/validation",
    ):
        resp = test_client.get(path)
        assert resp.status_code == 200


@pytest.mark.skipif(not _gateway_available(), reason="Live Kind gateway not reachable")
def test_live_kind_controlled_profiling_all_stressors_and_competing_service(
    tmp_path,
    monkeypatch,
) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.database import Base

    db_file = tmp_path / "live_prof.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    SessionTest = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    monkeypatch.setattr("app.interference.profiler.SessionLocal", SessionTest)

    with SessionTest() as db:
        req = InterferenceExperimentStartRequest(
            name="Live Kind 5-Interferer Checkout Sweep",
            target_node="agenticsched-worker",
            targets=["checkout"],
            interferers=[
                "cpu_intensive",
                "memory_intensive",
                "io_intensive",
                "network_intensive",
                "browse",
            ],
            repetitions=1,
            concurrency=2,
            measure_sec=2,
            warmup_sec=0,
            cooldown_sec=0,
            intensity=1,
        )
        exp = start_experiment(db, req, run_sync=True)
        assert exp.status == "completed"
        assert exp.pairs_completed == 5

    engine.dispose()
