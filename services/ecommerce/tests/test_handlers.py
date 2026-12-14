"""Unit tests for e-commerce handlers, shared state consistency, and stressors."""

import asyncio
import os
import sys
from pathlib import Path

os.environ["STATE_BACKEND"] = "memory"

from app import core, handlers
from app.store import SharedStateStore
from fastapi import FastAPI
from fastapi.testclient import TestClient

ECOMMERCE_DIR = str(Path(__file__).resolve().parents[1])
if ECOMMERCE_DIR not in sys.path:
    sys.path.insert(0, ECOMMERCE_DIR)


def _make_role_client(role: str) -> TestClient:
    core.SERVICE_ROLE = role
    app = FastAPI()
    app.include_router(handlers.build_role_router(role))
    return TestClient(app)


def test_payment_service_always_simulated() -> None:
    client = _make_role_client("payment")
    resp = client.post("/payment/authorize", json={"user_id": "usr-001", "amount": 99.5})
    assert resp.status_code == 200
    body = resp.json()
    assert body["authorized"] is True
    assert body["simulated"] is True


def test_authentication_rejects_invalid_cart_token() -> None:
    client = _make_role_client("authentication")
    resp = client.post(
        "/auth/authorize-cart",
        json={"user_id": "usr-001", "sku": "SKU-101", "qty": 1, "token": "bad-token"},
    )
    assert resp.status_code == 401


def test_background_worker_executes_all_stressor_types() -> None:
    client = _make_role_client("background-workers")
    for job_type, expected_profile in [
        ("cpu_intensive", "cpu_intensive"),
        ("memory_intensive", "memory_intensive"),
        ("io_intensive", "io_intensive"),
    ]:
        resp = client.post(
            "/background/execute",
            json={"job_type": job_type, "batch_size": 15, "intensity": 1},
        )
        assert resp.status_code == 200
        job = resp.json()["job"]
        assert job["status"] == "completed"
        assert job["priority_class"] == "low"
        assert job["metrics"]["profile"] == expected_profile


def test_shared_state_atomic_stock_prevents_overselling() -> None:
    async def run_concurrent() -> tuple[int, int, int]:
        store = SharedStateStore()
        await store.set_stock("SKU-RACE", 5)

        async def try_buy() -> bool:
            ok, _ = await store.reserve_stock([{"sku": "SKU-RACE", "qty": 2}], strict_stock=True)
            return ok

        outcomes = await asyncio.gather(*[try_buy() for _ in range(6)])
        remaining = await store.get_stock("SKU-RACE")
        successes = sum(1 for o in outcomes if o)
        failures = sum(1 for o in outcomes if not o)
        return successes, failures, remaining

    successes, failures, remaining = asyncio.run(run_concurrent())
    assert successes == 2
    assert failures == 4
    assert remaining == 1
