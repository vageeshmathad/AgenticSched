# Phase 3 Pre-Implementation Analysis — Shared State Consistency

**Date:** 2026-12-14  
**Context:** Transitioning the 14-service e-commerce suite from Phase 2 single-replica functional verification to Phase 3 concurrent multi-user Locust load testing and Phase 7–10 replica scaling/migration.

---

## 1. Problem Statement

In Phase 2, `CARTS`, `INVENTORY_STOCK`, and `ORDERS` resided in process-local Python dictionaries inside individual `cart`, `inventory`, and `order` pods. Under Phase 3+ conditions:
- **Horizontal Scaling / Pod Migration:** Scaling `cart`, `inventory`, or `order` replicas > 1 (or migrating pods across worker nodes) routes consecutive user requests to different pods, causing missing carts (`Cart empty`), lost order history during **Order Tracking**, and diverged stock counts.
- **Concurrent Checkout Races:** Simultaneous checkouts reading and decrementing `INVENTORY_STOCK` without atomic server-side operations can oversell stock or lose updates.

---

## 2. Candidate Evaluation: Redis vs. PostgreSQL

| Criterion | Redis (`redis:7-alpine`) | PostgreSQL (`postgres:16-alpine`) |
|-----------|--------------------------|-----------------------------------|
| **Memory Footprint** | ~25–35 MB RAM | ~120–200 MB RAM + connection pooler overhead |
| **Atomic Stock Reservation** | Native single-threaded Lua script (`EVAL`) / `HINCRBY` | Row-level `SELECT ... FOR UPDATE` transactions |
| **Schema & Ops Complexity** | Zero migrations; key-value/hash/list structures fit carts, stock ledger, and order records directly | Requires SQL schema DDL, migrations, and driver pooling across 4+ services |
| **Startup & Recovery** | < 1.5s readiness | ~5–10s initialization |

**Decision (`ADR-009`):** Deploy a single lightweight **`redis:7-alpine`** instance (`redis.ecommerce.svc.cluster.local:6379`) inside the `ecommerce` namespace with `emptyDir` / bounded memory (`64Mi` request, `192Mi` limit), paired with an in-memory fallback adapter strictly for offline unit tests.

---

## 3. Consistency Guarantees Implemented

1. **Shared Carts (`cart:{user_id}`):** Redis Hash mapping `sku -> qty`; atomic `HINCRBY` on add, `HGETALL` on read/checkout, and `DEL` on checkout completion (so completed carts do not double-checkout).
2. **Atomic Inventory Reservation (`inventory:stock`):** Redis Lua script checks all line items in a single atomic execution before decrementing any SKU—preventing partial reservations or negative stock under concurrent checkouts. Restock helper/floor prevents synthetic load tests from permanently exhausting catalog stock unless explicitly testing stockout errors.
3. **Shared Orders & Order Tracking (`order:{order_id}`, `orders:user:{user_id}`):** Orders written by any `order` pod are immediately queryable via `GET /api/orders/{order_id}` or `GET /api/orders/user/{user_id}` (`Gateway -> Order`) regardless of replica count.
