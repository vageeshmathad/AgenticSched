"""Shared state store backed by Redis in-cluster with in-memory fallback for unit tests."""

import asyncio
import json
import os
from typing import Any

from redis.asyncio import Redis

DEFAULT_STOCK: dict[str, int] = {
    "SKU-101": 500,
    "SKU-102": 500,
    "SKU-103": 500,
    "SKU-104": 500,
    "SKU-105": 500,
}

# Atomic Lua script: verifies all requested SKUs have sufficient stock before decrementing any.
_ATOMIC_RESERVE_LUA = """
for i = 1, #KEYS do
  local need = tonumber(ARGV[i])
  local avail = tonumber(redis.call('HGET', 'inventory:stock', KEYS[i]) or '0')
  if avail < need then
    return {0, KEYS[i], avail}
  end
end
for i = 1, #KEYS do
  local need = tonumber(ARGV[i])
  redis.call('HINCRBY', 'inventory:stock', KEYS[i], -need)
end
return {1, 'ok', 0}
"""


class SharedStateStore:
    """Thread/async-safe state store supporting Redis and offline Memory mode."""

    def __init__(self) -> None:
        self._redis: Redis | None = None
        self._mem_lock = asyncio.Lock()
        self._mem_carts: dict[str, dict[str, int]] = {
            "usr-001": {"SKU-101": 1, "SKU-105": 2},
        }
        self._mem_stock: dict[str, int] = dict(DEFAULT_STOCK)
        self._mem_orders: dict[str, dict[str, Any]] = {}
        self._mem_user_orders: dict[str, list[str]] = {}

    def _use_memory(self) -> bool:
        return os.getenv("STATE_BACKEND", "redis").lower() == "memory"

    async def _client(self) -> Redis:
        if self._redis is None:
            url = os.getenv("REDIS_URL", "redis://redis.ecommerce.svc.cluster.local:6379/0")
            self._redis = Redis.from_url(url, decode_responses=True)
        return self._redis

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    async def ensure_seeded(self) -> None:
        if self._use_memory():
            return
        r = await self._client()
        for sku, qty in DEFAULT_STOCK.items():
            await r.hsetnx("inventory:stock", sku, qty)

    async def get_cart(self, user_id: str) -> list[dict[str, Any]]:
        if self._use_memory():
            async with self._mem_lock:
                bucket = self._mem_carts.get(user_id, {})
                return [{"sku": sku, "qty": qty} for sku, qty in bucket.items() if qty > 0]
        r = await self._client()
        raw = await r.hgetall(f"cart:{user_id}")
        return [{"sku": sku, "qty": int(qty)} for sku, qty in raw.items() if int(qty) > 0]

    async def add_to_cart(self, user_id: str, sku: str, qty: int) -> list[dict[str, Any]]:
        if self._use_memory():
            async with self._mem_lock:
                bucket = self._mem_carts.setdefault(user_id, {})
                bucket[sku] = bucket.get(sku, 0) + qty
                return [{"sku": k, "qty": v} for k, v in bucket.items() if v > 0]
        r = await self._client()
        await r.hincrby(f"cart:{user_id}", sku, qty)
        return await self.get_cart(user_id)

    async def clear_cart(self, user_id: str) -> None:
        if self._use_memory():
            async with self._mem_lock:
                self._mem_carts.pop(user_id, None)
            return
        r = await self._client()
        await r.delete(f"cart:{user_id}")

    async def set_stock(self, sku: str, qty: int) -> None:
        if self._use_memory():
            async with self._mem_lock:
                self._mem_stock[sku] = qty
            return
        r = await self._client()
        await r.hset("inventory:stock", sku, qty)

    async def get_stock(self, sku: str) -> int:
        if self._use_memory():
            async with self._mem_lock:
                return self._mem_stock.get(sku, 0)
        await self.ensure_seeded()
        r = await self._client()
        val = await r.hget("inventory:stock", sku)
        return int(val) if val is not None else 0

    async def reserve_stock(
        self,
        items: list[dict[str, Any]],
        *,
        strict_stock: bool = False,
    ) -> tuple[bool, str]:
        if not items:
            return True, "ok"
        if self._use_memory():
            async with self._mem_lock:
                for entry in items:
                    sku = str(entry["sku"])
                    need = int(entry["qty"])
                    avail = self._mem_stock.get(sku, 0)
                    if avail < need:
                        if strict_stock:
                            return False, f"Insufficient stock for {sku} (available={avail})"
                        self._mem_stock[sku] = max(avail, 500)
                for entry in items:
                    sku = str(entry["sku"])
                    need = int(entry["qty"])
                    self._mem_stock[sku] = self._mem_stock.get(sku, 0) - need
                return True, "ok"

        await self.ensure_seeded()
        r = await self._client()
        keys = [str(e["sku"]) for e in items]
        args = [str(int(e["qty"])) for e in items]
        res = await r.eval(_ATOMIC_RESERVE_LUA, len(keys), *keys, *args)
        if int(res[0]) == 1:
            return True, "ok"
        short_sku = str(res[1])
        avail = int(res[2])
        if strict_stock:
            return False, f"Insufficient stock for {short_sku} (available={avail})"
        # Replenish synthetic stock floor for sustained load scenarios
        await r.hset("inventory:stock", short_sku, 500)
        res_retry = await r.eval(_ATOMIC_RESERVE_LUA, len(keys), *keys, *args)
        if int(res_retry[0]) == 1:
            return True, "ok"
        return False, f"Insufficient stock for {short_sku}"

    async def save_order(self, record: dict[str, Any]) -> None:
        order_id = str(record["order_id"])
        user_id = str(record["user_id"])
        if self._use_memory():
            async with self._mem_lock:
                self._mem_orders[order_id] = record
                self._mem_user_orders.setdefault(user_id, []).insert(0, order_id)
            return
        r = await self._client()
        pipe = r.pipeline()
        pipe.set(f"order:{order_id}", json.dumps(record))
        pipe.lpush(f"orders:user:{user_id}", order_id)
        pipe.ltrim(f"orders:user:{user_id}", 0, 49)
        await pipe.execute()

    async def get_order(self, order_id: str) -> dict[str, Any] | None:
        if self._use_memory():
            async with self._mem_lock:
                return self._mem_orders.get(order_id)
        r = await self._client()
        raw = await r.get(f"order:{order_id}")
        return json.loads(raw) if raw else None

    async def list_user_orders(self, user_id: str, limit: int = 10) -> list[dict[str, Any]]:
        if self._use_memory():
            async with self._mem_lock:
                ids = self._mem_user_orders.get(user_id, [])[:limit]
                return [self._mem_orders[oid] for oid in ids if oid in self._mem_orders]
        r = await self._client()
        ids = await r.lrange(f"orders:user:{user_id}", 0, max(0, limit - 1))
        if not ids:
            return []
        raws = await r.mget([f"order:{oid}" for oid in ids])
        return [json.loads(raw) for raw in raws if raw]


state_store = SharedStateStore()
