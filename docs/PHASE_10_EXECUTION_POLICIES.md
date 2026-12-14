# Phase 10 — Execution Safety Policies

Configured via `ExecutionPolicyConfigOut` (`backend/app/schemas/execution.py`) and persisted in `PlatformSettingRecord` (`execution_policy_config`):

- **Allowed Namespaces:** `["ecommerce"]`
- **Allowed Deployments:** 14 e-commerce service deployments (`gateway`, `authentication`, `user`, `catalog`, `search`, `recommendation`, `cart`, `inventory`, `pricing`, `payment`, `shipping`, `order`, `notification`, `background-workers`). `redis` is explicitly excluded.
- **Replica Bounds:** `min_replicas = 1`, `max_replicas = 5`, `max_replica_increase_per_op = 2`, `max_replica_decrease_per_op = 2`.
- **Checkout Protection:** `protected_min_checkout_replicas = 1` across `CHECKOUT_CRITICAL_DEPLOYMENTS` (`gateway`, `cart`, `inventory`, `pricing`, `payment`, `shipping`, `order`, `notification`).
- **Concurrency, Cooldown & Timeouts:** `max_concurrent_executions = 1`, `cooldown_sec = 15`, `execution_timeout_sec = 30`, `rollout_timeout_sec = 45`, `plan_ttl_sec = 600`.
- **Capacity Headroom & Rollback:** `headroom_fraction = 0.15`, `rollback_latency_threshold_ms = 600.0`.
