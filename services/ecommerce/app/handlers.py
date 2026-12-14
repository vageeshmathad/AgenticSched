"""Role-specific business logic and service-chain handlers for all 14 microservices."""

import asyncio
import hashlib
import os
import tempfile
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core import call_downstream, pod_identity, simulate_cpu_work
from app.store import state_store
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

USERS = {
    "alice@example.com": {"user_id": "usr-001", "name": "Alice Chen", "tier": "prime"},
    "bob@example.com": {"user_id": "usr-002", "name": "Bob Patel", "tier": "standard"},
    "carol@example.com": {"user_id": "usr-003", "name": "Carol Diaz", "tier": "prime"},
    "dave@example.com": {"user_id": "usr-004", "name": "Dave Kim", "tier": "standard"},
}

CATALOG_ITEMS = [
    {"sku": "SKU-101", "name": "Mechanical Keyboard Pro", "category": "peripherals", "price": 129.0, "stock": 500},
    {"sku": "SKU-102", "name": "USB-C NVMe Enclosure", "category": "storage", "price": 49.5, "stock": 500},
    {"sku": "SKU-103", "name": "4K Ergonomic Monitor", "category": "displays", "price": 449.0, "stock": 500},
    {"sku": "SKU-104", "name": "Noise-Canceling Headset", "category": "audio", "price": 199.0, "stock": 500},
    {"sku": "SKU-105", "name": "GaN 140W Charger", "category": "power", "price": 79.0, "stock": 500},
]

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
    strict_stock: bool = False


class BackgroundJobRequest(BaseModel):
    job_type: str = Field(
        default="recommendation_retraining",
        pattern=(
            "^(recommendation_retraining|reporting|inventory_sync|bulk_notifications|"
            "cpu_intensive|memory_intensive|io_intensive|network_intensive)$"
        ),
    )
    batch_size: int = Field(default=25, ge=1, le=500)
    intensity: int = Field(default=1, ge=1, le=5)


def _run_bounded_cpu_work(intensity: int) -> dict[str, Any]:
    # Cap bounded CPU spin so pods do not starve health probes
    budget_ms = min(150, intensity * 25)
    deadline = time.perf_counter() + (budget_ms / 1000.0)
    digest = b"agenticsched"
    iters = 0
    while time.perf_counter() < deadline:
        digest = hashlib.sha256(digest).digest()
        iters += 1
    return {"profile": "cpu_intensive", "iterations": iters, "budget_ms": budget_ms}


def _run_bounded_memory_work(intensity: int) -> dict[str, Any]:
    mb = min(8, intensity * 2)
    buf = bytearray(mb * 1024 * 1024)
    # Touch pages gently then release immediately
    step = 4096
    for idx in range(0, len(buf), step):
        buf[idx] = 1
    checksum = len(buf)
    del buf
    return {"profile": "memory_intensive", "allocated_mb": mb, "bytes_touched": checksum}


def _run_bounded_io_work(intensity: int) -> dict[str, Any]:
    kb = min(512, intensity * 128)
    payload = b"X" * (kb * 1024)
    with tempfile.NamedTemporaryFile(delete=True) as tmp:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.seek(0)
        read_len = len(tmp.read())
    return {"profile": "io_intensive", "bytes_written_read": read_len}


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

        @router.get("/api/orders/user/{user_id}")
        async def gw_user_orders(
            user_id: str,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "order_tracking", "350")
            downstream = await call_downstream(
                "order",
                "GET",
                f"/order/user/{user_id}",
                headers=headers,
            )
            return {
                "chain": "order_tracking",
                "priority_class": "normal",
                "trace": [{"step": "gateway", **pod_identity()}, *downstream.pop("trace", [])],
                **downstream,
            }

        @router.get("/api/orders/{order_id}")
        async def gw_order_detail(
            order_id: str,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            headers = _trace_headers(x_request_id, "order_tracking", "350")
            downstream = await call_downstream(
                "order",
                "GET",
                f"/order/{order_id}",
                headers=headers,
            )
            return {
                "chain": "order_tracking",
                "priority_class": "normal",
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
            items = await state_store.get_cart(user_id)
            return {
                "cart": {"user_id": user_id, "items": items},
                "trace": [{"step": "cart", **pod_identity()}],
            }

        @router.post("/cart/items")
        async def cart_add(payload: dict[str, Any]) -> dict[str, Any]:
            await simulate_cpu_work(5.0)
            user_id = str(payload["user_id"])
            sku = str(payload["sku"])
            qty = int(payload["qty"])
            bucket = await state_store.add_to_cart(user_id, sku, qty)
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
            items = await state_store.get_cart(payload.user_id)
            if not items:
                items = [{"sku": "SKU-101", "qty": 1}]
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
                    "strict_stock": payload.strict_stock,
                },
                headers=headers,
            )
            await state_store.clear_cart(payload.user_id)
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
            strict = bool(payload.get("strict_stock", False))
            ok, msg = await state_store.reserve_stock(items, strict_stock=strict)
            if not ok:
                raise HTTPException(status_code=409, detail=msg)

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
            await state_store.save_order(record)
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

        @router.get("/order/user/{user_id}")
        async def order_list_for_user(user_id: str) -> dict[str, Any]:
            await simulate_cpu_work(4.0)
            orders = await state_store.list_user_orders(user_id, limit=10)
            return {
                "user_id": user_id,
                "orders": orders,
                "trace": [{"step": "order", **pod_identity()}],
            }

        @router.get("/order/{order_id}")
        async def order_get(order_id: str) -> dict[str, Any]:
            await simulate_cpu_work(4.0)
            order = await state_store.get_order(order_id)
            if order is None:
                raise HTTPException(status_code=404, detail=f"Order '{order_id}' not found")
            return {
                "order": order,
                "trace": [{"step": "order", **pod_identity()}],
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
                    "payload_bytes": len(str(payload)),
                },
                "trace": [{"step": "notification", **pod_identity()}],
            }

    elif role == "background-workers":
        @router.post("/background/execute")
        async def background_execute(
            payload: BackgroundJobRequest,
            x_request_id: str | None = Header(default=None),
        ) -> dict[str, Any]:
            # Map domain job names and explicit stressor types to bounded execution profiles
            job_type = payload.job_type
            metrics: dict[str, Any] = {}
            if job_type in ("cpu_intensive", "recommendation_retraining"):
                metrics = await asyncio.to_thread(_run_bounded_cpu_work, payload.intensity)
            elif job_type in ("memory_intensive", "reporting"):
                metrics = await asyncio.to_thread(_run_bounded_memory_work, payload.intensity)
            elif job_type in ("io_intensive", "inventory_sync"):
                metrics = await asyncio.to_thread(_run_bounded_io_work, payload.intensity)
            elif job_type in ("network_intensive", "bulk_notifications"):
                headers = _trace_headers(x_request_id, "background")
                fanout_count = min(5, max(1, payload.intensity))
                blob = "N" * (min(32, payload.batch_size) * 256)
                await asyncio.gather(
                    *[
                        call_downstream(
                            "notification",
                            "POST",
                            "/notification/send",
                            json_body={
                                "order_id": f"bulk-{idx}",
                                "channel": "bulk",
                                "digest": blob,
                            },
                            headers=headers,
                        )
                        for idx in range(fanout_count)
                    ]
                )
                metrics = {
                    "profile": "network_intensive",
                    "fanout_requests": fanout_count,
                    "payload_bytes_per_req": len(blob),
                }

            job = {
                "job_id": f"bg-{uuid.uuid4().hex[:8]}",
                "job_type": job_type,
                "batch_size": payload.batch_size,
                "intensity": payload.intensity,
                "status": "completed",
                "priority_class": "low",
                "metrics": metrics,
                "executed_at": datetime.now(UTC).isoformat(),
            }
            BACKGROUND_JOBS.append(job)
            return {
                "job": job,
                "trace": [{"step": "background-workers", **pod_identity()}],
            }

    return router
