"""Unit tests for the e-commerce microservice handlers (offline in-process)."""

from app import core, handlers
from fastapi import FastAPI
from fastapi.testclient import TestClient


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


def test_background_worker_executes_valid_job_types() -> None:
    client = _make_role_client("background-workers")
    resp = client.post(
        "/background/execute",
        json={"job_type": "inventory_sync", "batch_size": 15},
    )
    assert resp.status_code == 200
    assert resp.json()["job"]["status"] == "completed"
    assert resp.json()["job"]["priority_class"] == "low"
