"""Role-specific business logic and service-chain handlers for all 14 microservices."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core import call_downstream, pod_identity, simulate_cpu_work
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

# In-pod lightweight state stores for Phase 2 functional workflows
USERS = {
    "alice@example.com": {"user_id": "usr-001", "name": "Alice Chen", "tier": "prime"},
    "bob@example.com": {"user_id": "usr-002", "name": "Bob Patel", "tier": "standard"},
}

CATALOG_ITEMS = [
    {"sku": "SKU-101", "name": "Mechanical Keyboard Pro", "category": "peripherals", "price": 129.0, "stock": 120},
    {"sku": "SKU-102", "name": "USB-C NVMe Enclosure", "category": "storage", "price": 49.5, "stock": 240},
    {"sku": "SKU-103", "name": "4K Ergonomic Monitor", "category": "displays", "price": 449.0, "stock": 65},
    {"sku": "SKU-104", "name": "Noise-Canceling Headset", "category": "audio", "price": 199.0, "stock": 95},
    {"sku": "SKU-105", "name": "GaN 140W Charger", "category": "power", "price": 79.0, "stock": 300},
]

CARTS: dict[str, list[dict[str, Any]]] = {
    "usr-001": [{"sku": "SKU-101", "qty": 1}, {"sku": "SKU-105", "qty": 2}],
}
INVENTORY_STOCK: dict[str, int] = {item["sku"]: int(item["stock"]) for item in CATALOG_ITEMS}
ORDERS: dict[str, dict[str, Any]] = {}
BACKGROUND_JOBS: list[dict[str, Any]] = []


def _trace_headers(
    request_id: str | None,
    request_class: str,
    deadline_ms: str | None = None,
) -> dict[str, str]:
    headers = {
        "X-Request-ID": request_id or str(uuid.uuid4())[:8],
        "X-Request-Class": request_class,
    }
    if deadline_ms:
        headers["X-Deadline-Ms"] = deadline_ms
    return headers


# ---------- Request Models ----------

class LoginRequest(BaseModel):
    email: str = "alice@example.com"
    password: str = "demo-secret"


class CartAddRequest(BaseModel):
    user_id: str = "usr-001"
    sku: str = "SKU-101"
    qty: int = Field(default=1, ge=1, le=20)
    token: str = "tok-usr-001"


class CheckoutRequest(BaseModel):
    user_id: str = "usr-001"
    payment_method: str = "simulated_card"
    shipping_tier: str = "express"


class BackgroundJobRequest(BaseModel):
    job_type: str = Field(
        default="recommendation_retraining",
        pattern="^(recommendation_retraining|reporting|inventory_sync|bulk_notifications)$",
    )
    batch_size: int = Field(default=25, ge=1, le=500)


# ---------- Routers per Role ----------

def build_role_router(role: str) -> APIRouter:
    router = APIRouter()

    if role == "gateway":
        @router.post("/api/login")
        async def gw_login(
            payload: LoginRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "login", "250")
            downstream = await call_downstream(
                "authentication",
                "POST",
                "/auth/login",
                json_body=payload.model_dump(),
                headers=headers,
            )
            return {
                "chain": "login",
                "priority_class": "high",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.get("/api/browse")
        async def gw_browse(
            q: str = Query(default="keyboard"),
            category: str | None = Query(default=None),
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "browse", "400")
            params = {"q": q}
            if category:
                params["category"] = category
            downstream = await call_downstream(
                "catalog",
                "GET",
                "/catalog/browse",
                params=params,
                headers=headers,
            )
            return {
                "chain": "browse",
                "priority_class": "normal",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.post("/api/cart")
        async def gw_cart_add(
            payload: CartAddRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "cart", "300")
            downstream = await call_downstream(
                "authentication",
                "POST",
                "/auth/authorize-cart",
                json_body=payload.model_dump(),
                headers=headers,
            )
            return {
                "chain": "cart",
                "priority_class": "high",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.get("/api/cart/{user_id}")
        async def gw_cart_get(
            user_id: str,
            token: str = Query(default="tok-usr-001"),
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "cart", "300")
            downstream = await call_downstream(
                "authentication",
                "GET",
                f"/auth/cart-session/{user_id}",
                params={"token": token},
                headers=headers,
            )
            return {
                "chain": "cart",
                "priority_class": "high",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.post("/api/checkout")
        async def gw_checkout(
            payload: CheckoutRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "checkout", "600")
            downstream = await call_downstream(
                "cart",
                "POST",
                "/cart/checkout",
                json_body=payload.model_dump(),
                headers=headers,
            )
            return {
                "chain": "checkout",
                "priority_class": "critical",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.post("/api/background/run")
        async def gw_background(
            payload: BackgroundJobRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "background")
            downstream = await call_downstream(
                "background-workers",
                "POST",
                "/background/execute",
                json_body=payload.model_dump(),
                headers=headers,
            )
            return {
                "chain": "background",
                "priority_class": "low",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

    elif role == "authentication":
        @router.post("/auth/login")
        async def auth_login(
            payload: LoginRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(8.0)
            headers = _trace_headers(x_request_id, "login", "250")
            user_resp = await call_downstream(
                "user",
                "GET",
                "/user/lookup",
                params={"email": payload.email},
                headers=headers,
            )
            user_id = user_resp["user"]["user_id"]
            token = f"tok-{user_id}-{hashlib.sha256(payload.email.encode()).hexdigest()[:6]}"
            return {
                "authenticated": True,
                "token": token,
                "user": user_resp["user"],
                "trace": [{"step": "authentication", **pod_identity()}, *user_resp.get("trace", [])],
            }

        @router.post("/auth/authorize-cart")
        async def auth_cart_add(
            payload: CartAddRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(5.0)
            if not payload.token.startswith("tok-"):
                raise HTTPException(status_code=401, detail="Invalid session token")
            headers = _trace_headers(x_request_id, "cart", "300")
            cart_resp = await call_downstream(
                "cart",
                "POST",
                "/cart/items",
                json_body={"user_id": payload.user_id, "sku": payload.sku, "qty": payload.qty},
                headers=headers,
            )
            return {
                "authorized": True,
                "cart": cart_resp["cart"],
                "trace": [{"step": "authentication", **pod_identity()}, *cart_resp.get("trace", [])],
            }

        @router.get("/auth/cart-session/{user_id}")
        async def auth_cart_get(
            user_id: str,
            token: str = Query(default="tok-usr-001"),
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(4.0)
            if not token.startswith("tok-"):
                raise HTTPException(status_code=401, detail="Invalid session token")
            headers = _trace_headers(x_request_id, "cart", "300")
            cart_resp = await call_downstream(
                "cart",
                "GET",
                f"/cart/{user_id}",
                headers=headers,
            )
            return {
                "authorized": True,
                "cart": cart_resp["cart"],
                "trace": [{"step": "authentication", **pod_identity()}, *cart_resp.get("trace", [])],
            }

    elif role == "user":
        @router.get("/user/lookup")
        async def user_lookup(email: str = Query(default="alice@example.com")) -> dict[str, Any]:
            await simulate_cpu_work(5.0)
            profile = USERS.get(
                email,
                {"user_id": "usr-guest", "name": "Guest Shopper", "tier": "standard"},
            )
            return {
                "user": {"email": email, **profile},
                "trace": [{"step": "user", **pod_identity()}],
            }

    elif role == "catalog":
        @router.get("/catalog/browse")
        async def catalog_browse(
            q: str = Query(default=""),
            category: str | None = Query(default=None),
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(6.0)
            headers = _trace_headers(x_request_id, "browse", "400")
            items = [
                item for item in CATALOG_ITEMS
                if category is None or item["category"] == category
            ]
            search_resp = await call_downstream(
                "search",
                "POST",
                "/search/query",
                json_body={"query": q, "candidates": items},
                headers=headers,
            )
            return {
                "results": search_resp["matches"],
                "recommendations": search_resp["recommendations"],
                "trace": [{"step": "catalog", **pod_identity()}, *search_resp.get("trace", [])],
            }

    elif role == "search":
        @router.post("/search/query")
        async def search_query(
            payload: dict[str, Any],
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(8.0)
            q = str(payload.get("query", "")).strip().lower()
            candidates = payload.get("candidates", CATALOG_ITEMS)
            matches = [
                item for item in candidates
                if not q or q in item["name"].lower() or q in item["category"].lower()
            ]
            if not matches:
                matches = candidates[:2]
            headers = _trace_headers(x_request_id, "browse", "400")
            rec_resp = await call_downstream(
                "recommendation",
                "POST",
                "/recommend/for-items",
                json_body={"skus": [m["sku"] for m in matches]},
                headers=headers,
            )
            return {
                "matches": matches,
                "recommendations": rec_resp["recommendations"],
                "trace": [{"step": "search", **pod_identity()}, *rec_resp.get("trace", [])],
            }

    elif role == "recommendation":
        @router.post("/recommend/for-items")
        async def recommend_items(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(10.0)
            seen = set(payload.get("skus", []))
            recs = [item for item in CATALOG_ITEMS if item["sku"] not in seen][:2]
            return {
                "recommendations": recs,
                "trace": [{"step": "recommendation", **pod_identity()}],
            }

    elif role == "cart":
        @router.get("/cart/{user_id}")
        async def cart_get(user_id: str) -> dict[str, Any]:
            await simulate_cpu_work(4.0)
            return {
                "cart": {"user_id": user_id, "items": CARTS.get(user_id, [])},
                "trace": [{"step": "cart", **pod_identity()}],
            }

        @router.post("/cart/items")
        async def cart_add(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(5.0)
            user_id = str(payload["user_id"])
            sku = str(payload["sku"])
            qty = int(payload["qty"])
            bucket = CARTS.setdefault(user_id, [])
            for entry in bucket:
                if entry["sku"] == sku:
                    entry["qty"] += qty
                    break
            else:
                bucket.append({"sku": sku, "qty": qty})
            return {
                "cart": {"user_id": user_id, "items": bucket},
                "trace": [{"step": "cart", **pod_identity()}],
            }

        @router.post("/cart/checkout")
        async def cart_checkout(
            payload: CheckoutRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(5.0)
            items = CARTS.get(payload.user_id) or [{"sku": "SKU-101", "qty": 1}]
            headers = _trace_headers(x_request_id, "checkout", "600")
            inv_resp = await call_downstream(
                "inventory",
                "POST",
                "/inventory/reserve",
                json_body={
                    "user_id": payload.user_id,
                    "items": items,
                    "payment_method": payload.payment_method,
                    "shipping_tier": payload.shipping_tier,
                },
                headers=headers,
            )
            return {
                **inv_resp,
                "trace": [{"step": "cart", **pod_identity()}, *inv_resp.pop("trace", [])],
            }

    elif role == "inventory":
        @router.post("/inventory/reserve")
        async def inventory_reserve(
            payload: dict[str, Any],
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(6.0)
            items = payload.get("items", [])
            for entry in items:
                sku = entry["sku"]
                qty = int(entry["qty"])
                available = INVENTORY_STOCK.get(sku, 100)
                if available < qty:
                    raise HTTPException(status_code=409, detail=f"Insufficient stock for {sku}")
                INVENTORY_STOCK[sku] = max(10, available - qty)

            headers = _trace_headers(x_request_id, "checkout", "600")
            pricing_resp = await call_downstream(
                "pricing",
                "POST",
                "/pricing/calculate",
                json_body=payload,
                headers=headers,
            )
            return {
                **pricing_resp,
                "trace": [{"step": "inventory", **pod_identity()}, *pricing_resp.pop("trace", [])],
            }

    elif role == "pricing":
        @router.post("/pricing/calculate")
        async def pricing_calculate(
            payload: dict[str, Any],
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(6.0)
            price_map = {item["sku"]: float(item["price"]) for item in CATALOG_ITEMS}
            items = payload.get("items", [])
            subtotal = round(
                sum(price_map.get(i["sku"], 50.0) * int(i["qty"]) for i in items),
                2,
            )
            tax = round(subtotal * 0.08, 2)
            headers = _trace_headers(x_request_id, "checkout", "600")

            # Parallel fan-out: Payment authorization (simulated) || Shipping quotation
            payment_task = call_downstream(
                "payment",
                "POST",
                "/payment/authorize",
                json_body={
                    "user_id": payload["user_id"],
                    "amount": round(subtotal + tax, 2),
                    "method": payload.get("payment_method", "simulated_card"),
                },
                headers=headers,
            )
            shipping_task = call_downstream(
                "shipping",
                "POST",
                "/shipping/quote",
                json_body={
                    "user_id": payload["user_id"],
                    "items": items,
                    "tier": payload.get("shipping_tier", "express"),
                },
                headers=headers,
            )
            payment_resp, shipping_resp = await asyncio.gather(payment_task, shipping_task)

            total = round(subtotal + tax + float(shipping_resp["shipping_cost"]), 2)
            order_resp = await call_downstream(
                "order",
                "POST",
                "/order/create",
                json_body={
                    "user_id": payload["user_id"],
                    "items": items,
                    "subtotal": subtotal,
                    "tax": tax,
                    "shipping_cost": shipping_resp["shipping_cost"],
                    "total": total,
                    "payment_auth_id": payment_resp["authorization_id"],
                    "payment_simulated": payment_resp["simulated"],
                    "shipping_tracking_ref": shipping_resp["quote_id"],
                },
                headers=headers,
            )
            return {
                "pricing": {"subtotal": subtotal, "tax": tax, "total": total},
                "payment": {
                    "authorization_id": payment_resp["authorization_id"],
                    "simulated": payment_resp["simulated"],
                },
                "shipping": {
                    "quote_id": shipping_resp["quote_id"],
                    "shipping_cost": shipping_resp["shipping_cost"],
                },
                "order": order_resp["order"],
                "notification": order_resp["notification"],
                "trace": [
                    {"step": "pricing", **pod_identity()},
                    {"step": "payment_parallel", **payment_resp["pod_info"]},
                    {"step": "shipping_parallel", **shipping_resp["pod_info"]},
                    *order_resp.get("trace", []),
                ],
            }

    elif role == "payment":
        @router.post("/payment/authorize")
        async def payment_authorize(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(12.0)
            return {
                "authorized": True,
                "simulated": True,
                "note": "Simulated payment authorization only; no real financial transaction.",
                "authorization_id": f"sim-auth-{uuid.uuid4().hex[:8]}",
                "amount": payload.get("amount", 0.0),
                "pod_info": pod_identity(),
            }

    elif role == "shipping":
        @router.post("/shipping/quote")
        async def shipping_quote(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(10.0)
            tier = payload.get("shipping_tier", "express")
            cost = 14.99 if tier == "express" else 5.99
            return {
                "quote_id": f"ship-{uuid.uuid4().hex[:8]}",
                "tier": tier,
                "shipping_cost": cost,
                "estimated_days": 2 if tier == "express" else 5,
                "pod_info": pod_identity(),
            }

    elif role == "order":
        @router.post("/order/create")
        async def order_create(
            payload: dict[str, Any],
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            await simulate_cpu_work(6.0)
            order_id = f"ord-{uuid.uuid4().hex[:8]}"
            record = {
                "order_id": order_id,
                "status": "confirmed",
                "created_at": datetime.now(UTC).isoformat(),
                **payload,
            }
            ORDERS[order_id] = record
            headers = _trace_headers(x_request_id, "checkout", "600")
            notif_resp = await call_downstream(
                "notification",
                "POST",
                "/notification/send",
                json_body={
                    "order_id": order_id,
                    "user_id": payload["user_id"],
                    "channel": "email",
                },
                headers=headers,
            )
            return {
                "order": record,
                "notification": notif_resp["dispatch"],
                "trace": [{"step": "order", **pod_identity()}, *notif_resp.get("trace", [])],
            }

    elif role == "notification":
        @router.post("/notification/send")
        async def notification_send(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(4.0)
            return {
                "dispatch": {
                    "notification_id": f"notif-{uuid.uuid4().hex[:8]}",
                    "order_id": payload.get("order_id"),
                    "channel": payload.get("channel", "email"),
                    "status": "queued",
                },
                "trace": [{"step": "notification", **pod_identity()}],
            }

    elif role == "background-workers":
        @router.post("/background/execute")
        async def background_execute(payload: BackgroundJobRequest) -> dict[str, Any]:
            await simulate_cpu_work(25.0)
            job = {
                "job_id": f"bg-{uuid.uuid4().hex[:8]}",
                "job_type": payload.job_type,
                "batch_size": payload.batch_size,
                "status": "completed",
                "priority_class": "low",
                "executed_at": datetime.now(UTC).isoformat(),
            }
            BACKGROUND_JOBS.append(job)
            return {
                "job": job,
                "trace": [{"step": "background-workers", **pod_identity()}],
            }

    return router
