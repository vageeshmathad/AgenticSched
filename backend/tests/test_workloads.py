"""Unit and live integration tests for Phase 3 workloads, Redis state, and Locust."""

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings

WORKLOADS_DIR = str(Path(__file__).resolve().parents[2] / "workloads")
if WORKLOADS_DIR not in sys.path:
    sys.path.insert(0, WORKLOADS_DIR)

from scenarios import (  # noqa: E402
    MAX_CONCURRENT_USERS,
    SCENARIOS,
    compute_target_users,
)

GATEWAY_URL = get_settings().gateway_url


def _gateway_available() -> bool:
    try:
        return httpx.get(f"{GATEWAY_URL}/healthz", timeout=2.0).status_code == 200
    except Exception:
        return False


def test_all_five_scenarios_and_traffic_curves() -> None:
    assert set(SCENARIOS.keys()) == {
        "steady",
        "flash_sale",
        "noisy_neighbour",
        "high_priority_burst",
        "gradual_drift",
    }

    # Steady stays constant and stops at duration
    assert compute_target_users("steady", 5, 20, 60, 5) == (20, 5.0)
    assert compute_target_users("steady", 60, 20, 60, 5) is None

    # Flash sale ramps up during peak window then cools down
    early = compute_target_users("flash_sale", 2, 20, 60, 5)
    peak = compute_target_users("flash_sale", 25, 20, 60, 5)
    late = compute_target_users("flash_sale", 50, 20, 60, 5)
    assert early is not None and peak is not None and late is not None
    assert early[0] < peak[0] and late[0] < peak[0]

    # Gradual drift ramps monotonically
    g_start = compute_target_users("gradual_drift", 0, 20, 100, 5)
    g_mid = compute_target_users("gradual_drift", 50, 20, 100, 5)
    g_end = compute_target_users("gradual_drift", 95, 20, 100, 5)
    assert g_start is not None and g_mid is not None and g_end is not None
    assert g_start[0] < g_mid[0] < g_end[0]

    # High-priority burst peaks mid-window
    b_low = compute_target_users("high_priority_burst", 2, 30, 100, 5)
    b_high = compute_target_users("high_priority_burst", 50, 30, 100, 5)
    assert b_low is not None and b_high is not None and b_low[0] < b_high[0]

    # Noisy neighbour respects safety ceiling
    capped = compute_target_users("noisy_neighbour", 10, 999, 60, 5)
    assert capped is not None and capped[0] == MAX_CONCURRENT_USERS


def test_workload_api_start_stop_persistence_and_guardrails(
    test_client: TestClient,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.services import workload_service

    class FakeRunner:
        def __init__(self) -> None:
            self.running = False
            self.stopped_containers: list[str] = []

        def start(self, run, run_dir: Path) -> str:
            self.running = True
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "snapshot.json").write_text(
                json.dumps(
                    {
                        "run_id": run.id,
                        "status": "running",
                        "active_users": run.concurrent_users,
                        "request_count": 48,
                        "error_count": 0,
                        "failure_rate": 0.0,
                        "throughput_rps": 12.4,
                        "avg_latency_ms": 22.1,
                        "p95_latency_ms": 41.8,
                        "per_class": {
                            "checkout": {
                                "requests": 12,
                                "failures": 0,
                                "avg_latency_ms": 34.0,
                                "p95_latency_ms": 51.0,
                                "rps": 3.1,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            return f"fake-{run.id}"

        def is_running(self, container_name: str) -> bool:
            return self.running

        def stop(self, container_name: str) -> None:
            self.running = False
            self.stopped_containers.append(container_name)

    fake = FakeRunner()
    monkeypatch.setattr(workload_service, "RUNS_DIR", tmp_path / "runs")
    workload_service.set_runner(fake)

    # Validation guard: >50 users rejected
    bad = test_client.post(
        "/api/v1/workloads/start",
        json={"scenario": "steady", "concurrent_users": 80, "duration_sec": 20},
    )
    assert bad.status_code == 422

    # Valid start
    started = test_client.post(
        "/api/v1/workloads/start",
        json={
            "scenario": "flash_sale",
            "concurrent_users": 10,
            "spawn_rate": 5,
            "duration_sec": 20,
            "seed": 123,
            "background_jobs": ["cpu_intensive"],
            "background_intensity": 2,
        },
    )
    assert started.status_code == 200
    run_id = started.json()["id"]

    # Second concurrent start rejected
    conflict = test_client.post(
        "/api/v1/workloads/start",
        json={"scenario": "steady", "concurrent_users": 5, "duration_sec": 10},
    )
    assert conflict.status_code == 422

    # Overview syncs snapshot metrics
    ov = test_client.get("/api/v1/workloads/overview").json()
    assert ov["active_run"]["id"] == run_id
    assert ov["active_run"]["request_count"] == 48
    assert ov["active_run"]["p95_latency_ms"] == 41.8

    # Stop transitions run and persists history
    stopped = test_client.post(f"/api/v1/workloads/{run_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    assert stopped.json()["request_count"] == 48
    assert fake.stopped_containers == [f"fake-{run_id}"]

    # Restore default runner
    workload_service.set_runner(workload_service.DockerLocustRunner())


@pytest.mark.skipif(not _gateway_available(), reason="Live Kind gateway not reachable")
def test_live_concurrent_journeys_redis_order_tracking_and_stressors() -> None:
    async def _run_concurrent_users() -> None:
        async with httpx.AsyncClient(base_url=GATEWAY_URL, timeout=12.0) as client:
            # Verify all 4 background stressor profiles
            for job_type, expected_profile in [
                ("cpu_intensive", "cpu_intensive"),
                ("memory_intensive", "memory_intensive"),
                ("io_intensive", "io_intensive"),
                ("network_intensive", "network_intensive"),
            ]:
                bg = await client.post(
                    "/api/background/run",
                    json={"job_type": job_type, "batch_size": 20, "intensity": 1},
                )
                assert bg.status_code == 200
                assert bg.json()["job"]["metrics"]["profile"] == expected_profile

            # Verify concurrent user cart + checkout + Redis order tracking
            async def user_flow(uid: str, sku: str) -> str:
                login = await client.post("/api/login", json={"email": "alice@example.com"})
                assert login.status_code == 200
                tok = login.json()["token"]
                cart = await client.post(
                    "/api/cart",
                    json={"user_id": uid, "sku": sku, "qty": 1, "token": tok},
                )
                assert cart.status_code == 200
                chk = await client.post(
                    "/api/checkout",
                    json={"user_id": uid, "payment_method": "simulated_card"},
                )
                assert chk.status_code == 200
                order_id = chk.json()["order"]["order_id"]
                track = await client.get(f"/api/orders/{order_id}")
                assert track.status_code == 200
                assert track.json()["order"]["order_id"] == order_id
                return order_id

            order_ids = await asyncio.gather(
                user_flow("usr-conc-1", "SKU-101"),
                user_flow("usr-conc-2", "SKU-102"),
                user_flow("usr-conc-3", "SKU-103"),
                user_flow("usr-conc-4", "SKU-104"),
            )
            assert len(set(order_ids)) == 4

    asyncio.run(_run_concurrent_users())


@pytest.mark.skipif(not _gateway_available(), reason="Live Kind gateway not reachable")
def test_live_docker_locust_start_and_stop(test_client: TestClient) -> None:
    started = test_client.post(
        "/api/v1/workloads/start",
        json={
            "scenario": "steady",
            "concurrent_users": 4,
            "spawn_rate": 4,
            "duration_sec": 15,
            "seed": 77,
            "background_jobs": ["cpu_intensive"],
            "background_intensity": 1,
            "target_url": GATEWAY_URL,
        },
    )
    assert started.status_code == 200
    run_id = started.json()["id"]

    # Poll until Locust records live requests against the Kind cluster
    latest = None
    for _ in range(12):
        time.sleep(1.2)
        latest = test_client.get(f"/api/v1/workloads/runs/{run_id}").json()
        if latest["request_count"] >= 5:
            break

    assert latest is not None
    assert latest["request_count"] >= 1
    assert latest["failure_rate"] == 0.0

    # Verify stop control works cleanly
    stopped = test_client.post(f"/api/v1/workloads/{run_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] in ("stopped", "completed")
