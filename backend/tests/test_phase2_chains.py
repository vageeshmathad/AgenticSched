"""Phase 2 integration tests verifying live Kind e-commerce service chains."""

import httpx
import pytest

from app.core.config import get_settings

GATEWAY_URL = get_settings().gateway_url


def _gateway_available() -> bool:
    try:
        r = httpx.get(f"{GATEWAY_URL}/healthz", timeout=2.0)
        return r.status_code == 200
    except Exception:
        return False


@pytest.mark.skipif(
    not _gateway_available(),
    reason=f"E-commerce gateway on {GATEWAY_URL} is not reachable",
)
def test_live_all_five_ecommerce_service_chains() -> None:
    with httpx.Client(base_url=GATEWAY_URL, timeout=10.0) as client:
        # 1. Login: Gateway -> Authentication -> User
        login = client.post(
            "/api/login",
            json={"email": "alice@example.com", "password": "demo-secret"},
        )
        assert login.status_code == 200
        login_data = login.json()
        assert login_data["authenticated"] is True
        assert [t["step"] for t in login_data["trace"]] == [
            "gateway",
            "authentication",
            "user",
        ]
        token = login_data["token"]

        # 2. Browse: Gateway -> Catalog -> Search -> Recommendation
        browse = client.get("/api/browse", params={"q": "keyboard"})
        assert browse.status_code == 200
        browse_data = browse.json()
        assert len(browse_data["results"]) >= 1
        assert [t["step"] for t in browse_data["trace"]] == [
            "gateway",
            "catalog",
            "search",
            "recommendation",
        ]

        # 3. Cart: Gateway -> Authentication -> Cart
        cart_add = client.post(
            "/api/cart",
            json={"user_id": "usr-001", "sku": "SKU-102", "qty": 1, "token": token},
        )
        assert cart_add.status_code == 200
        cart_data = cart_add.json()
        assert cart_data["authorized"] is True
        assert [t["step"] for t in cart_data["trace"]] == [
            "gateway",
            "authentication",
            "cart",
        ]

        # 4. Checkout: Gateway -> Cart -> Inventory -> Pricing
        #    -> (Payment[Sim] || Shipping) -> Order -> Notification
        checkout = client.post(
            "/api/checkout",
            json={
                "user_id": "usr-001",
                "payment_method": "simulated_card",
                "shipping_tier": "express",
            },
        )
        assert checkout.status_code == 200
        chk_data = checkout.json()
        assert chk_data["payment"]["simulated"] is True
        assert chk_data["order"]["status"] == "confirmed"
        assert chk_data["notification"]["status"] == "queued"
        assert [t["step"] for t in chk_data["trace"]] == [
            "gateway",
            "cart",
            "inventory",
            "pricing",
            "payment_parallel",
            "shipping_parallel",
            "order",
            "notification",
        ]
        # Verify distinct pods executed the hops
        pods = {t["pod"] for t in chk_data["trace"]}
        assert len(pods) == 8

        # 5. Background operations (all 4 job types)
        for job_type in (
            "recommendation_retraining",
            "reporting",
            "inventory_sync",
            "bulk_notifications",
        ):
            bg = client.post(
                "/api/background/run",
                json={"job_type": job_type, "batch_size": 10},
            )
            assert bg.status_code == 200
            bg_data = bg.json()
            assert bg_data["job"]["status"] == "completed"
            assert [t["step"] for t in bg_data["trace"]] == [
                "gateway",
                "background-workers",
            ]
