# Phase 9 — Final Scheduling Performance and Distributed-Consistency Audit

**Project:** AgenticSched  
**Audit Scope:** Phase 9 Request-Level Scheduling Engine (`backend/app/scheduling/`, `backend/app/api/routers/scheduling.py`, `infra/k8s/`)  
**Phase Boundary:** No Phase 10+ autonomous Kubernetes mutations implemented.

---

## 1. Live Checkout SLA Investigation (`1658.38 ms` Root Cause)

The Phase 9 report recorded an initial live Kind checkout (`req-e03bea1b`, `execution_mode="live_gateway"`, `provenance="actual"`) with `end_to_end_ms = 1658.38 ms` against the `600 ms` checkout SLA target.

Inspecting `req-e03bea1b` in `phase9_live_results.json` and `backend/app/scheduling/service.py` revealed two distinct causes:

1. **Synchronous Signal Gathering Inside the Queue Wait Window (`866.93 ms` / `52.3%`):**  
   In the original `submit_and_schedule_request` implementation, `_gather_phase5_to_8_signals(db)` ran **after** `classify_request()` and `queue_manager.enqueue()`, calling `get_interference_overview(db)` and `get_latest_class_forecasts(db)` synchronously on every request. Because `queue_wait_ms` was measured from `target_env.arrived_at`, those `866.93 ms` of DB/Prometheus queries were both experienced and recorded as queue waiting time even with zero competing requests.
2. **Uncached Cold HTTP Connection + Pod Warmup (`791.45 ms` / `47.7%`):**  
   `_execute_live_gateway` created a fresh `httpx.Client` per request. Additionally, `services/ecommerce` Gateway (`POST /api/checkout`) returns `trace` entries containing `step`, `service`, and `pod` without per-hop timestamps, so `_execute_live_gateway` split `791.45 ms` evenly across 8 spans (`98.93 ms` per span) as an equal-split approximation; individual downstream hop durations and parallel branch (`payment_parallel || shipping_parallel`) wall-clock times are **not** instrumented separately by the Gateway pod.

---

## 2. Latency Breakdown and Repeated Measurements

### A. Direct Kind Gateway Baseline (`http://127.0.0.1:8080/api/checkout`, `n = 10`, `concurrency = 1`)
- **Mean:** `97.88 ms` (`min = 81.89 ms`, `P95 = 144.14 ms`, `max = 185.04 ms`).

### B. Repeated Valid Live Checkout Measurements (`POST /api/v1/scheduling/requests/submit`, `execution_mode="live_gateway"`, `provenance="actual"`)
Using distinct reproducible user carts (`usr-s42-seq-00..19` and `usr-s42-c4-00..23`, `SKU-102`, `qty=1` per user, preserving unmodified checkout business logic) after adding the 10-second signal cache, pre-arrival signal refresh, and pooled `_LIVE_HTTP_CLIENT`:

#### Metric Definitions & Denominators
- **Overall Checkout Completion Rate:** $\text{completed} / \text{total\_requests}$
- **Business Validation Failure Rate:** $\text{business\_validation\_failures} / \text{total\_requests}$ (HTTP `4xx`, e.g., empty cart or insufficient stock; **never** classified as a latency SLA violation)
- **Infrastructure Failure Rate:** $\text{infrastructure\_failures} / \text{total\_requests}$ (HTTP `5xx` / connection error)
- **Timeout Rate:** $\text{timeouts} / \text{total\_requests}$ (`httpx.TimeoutException`; reported separately)
- **Completed-Request Latency SLA Violation Rate:** $\text{count}(\text{completed} \land \text{end\_to\_end\_ms} > 600) / \text{completed}$

| Run | Total | Completed | Biz Fail | Infra Fail | Timeouts | Other Fail | Completion Rate | Completed Mean (ms) | Completed P95 (ms) | Completed P99 (ms) | Completed Mean Wait (ms) | Completed Mean Exec (ms) | Completed SLA Violation Rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `valid_seq_20` (`c=1`) | 20 | 20 | 0 | 0 | 0 | 0 | 100.0% | 87.61 | 97.82 | 133.53 | 0.12 | 87.49 | 0.0% (`0/20`) |
| `valid_conc4_24` (`c=4`) | 24 | 24 | 0 | 0 | 0 | 0 | 100.0% | 112.13 | 256.99 | 296.45 | 0.12 | 112.01 | 0.0% (`0/24`) |

- **Earlier Shared-Cart Run Note:** In the prior audit pass where a single `usr-001` cart was reused without per-request replenishment, `2/20` sequential and `4/24` concurrent requests failed on cart/stock state; under the corrected reporting rules, those are business validation failures (`failure_category="business_validation"`), separate from completed-request latency SLA violations.
- **Trace Accuracy:** Gateway pods return `step`, `service`, and `pod` without per-hop timestamps. `_execute_live_gateway` labels equal-split hop spans explicitly as `stage="live_gateway_estimated_split"` so they are never mistaken for independent per-service latency measurements.
- **Signal Cache Freshness:** `_gather_phase5_to_8_signals` records `collected_at`, `cached` (`True`/`False`), and `cache_age_sec`, exposes them in `SchedulingOverviewOut.notes` (observed live: `collected_at=2026-12-14T19:19:15.867379+00:00, cached=True, age=3.097s, intf=None, forecast_ratio=None`), and preserves `None` when Phase 5/6 sources are unavailable.

*(Note: All live measurements above are `provenance="actual"` HTTP calls to the 4-node Kind cluster, strictly distinct from the synthetic discrete-event simulations in Section 4.)*

---

## 3. Queue Consistency and Gateway Replica Findings

Inspected `backend/app/scheduling/queue_manager.py`, `infra/k8s/redis.yaml`, and `kubectl --context kind-agenticsched -n ecommerce get deploy,svc,pods -o wide`:

- **Kind Gateway Replicas:** `deployment.apps/gateway` runs **`1/1` replica** (`pod/gateway-77cf79cc75-w9k9d` on `agenticsched-worker`, `NodePort 8000:30080`). All 14 e-commerce deployments and `redis` (`redis:7-alpine`, `ClusterIP 10.96.122.49:6379`) run `1/1` replica.
- **Process-Local Queue State:** `BoundedRequestQueueManager` stores `self._queue` and `self._wfq` in Python memory guarded by `threading.RLock()`. Capacity caps, FIFO/priority/WFQ/EDF/Adaptive ordering, and cancellation are thread-safe **within a single control-plane Uvicorn process**, **not** across multiple OS processes or Kubernetes pods.
- **Redis Usage:** Redis (`SET sched:idem:{key} ... NX EX 3600` and `sched:queue:overview` JSON snapshot) is used for **idempotency claiming and snapshot mirroring only**, not for distributed `LPUSH`/sorted-set queueing. Furthermore, in the Kind cluster `redis` is a `ClusterIP` service without a host NodePort, so host-side Uvicorn runs without `SCHEDULER_REDIS_URL` port-forwarded operate with `in_memory` fallback.
- **Audit Fix Applied:** Updated `queue_manager.snapshot()` so `queue_backend` reports `"redis_idem_local_queue"` when Redis is reachable and `"in_memory"` when not—never claiming `"redis"` as a distributed queue.
- **Dequeue Atomicity Fix Applied:** In the synchronous `/requests/submit` path, `dispatch_next()` previously popped a peer request if a higher-priority peer was ahead, while cancelling `req_id`—which could drop the peer request without executing it. Replaced with `dispatch_for_caller(req_id, ...)` which atomically prunes expired envelopes and pops only `req_id` under `self._lock`.

---

## 4. Benchmark Reproducibility Findings

Audited `backend/app/scheduling/experiments.py` and `phase9_live_results.json`:

- **Equivalent Workloads:** For a given `(scenario, request_count, concurrency, seed)`, `run_seeded_policy_simulation` generates the identical `arrivals` list from `np.random.default_rng(seed)` and feeds it to every policy (`fifo`, `strict_priority`, `weighted_fair_queuing`, `earliest_deadline_first`, `adaptive_priority`).
- **Persistence:** `SchedulingExperimentRecord` and `SchedulingMetricRecord` persist `scenario`, `seed`, `repeat_seeds`, `request_count`, `concurrency`, `provenance="synthetic"`, and per-policy metrics.
- **Distinction from Live Gateway:** The `200`-request, `24`-concurrency benchmark uses synthetic arrival streams and `_service_duration_ms` distributions (`provenance="synthetic"`) and is explicitly separated from `live_gateway` (`provenance="actual"`).
- **Verified `high_priority_burst` Figures (`sexp-e8c4756d`, `200` reqs, `concurrency=24`, `seed=42`, `repeat_seeds=3`):**
  - `strict_priority`: `checkout_success_rate = 93.4%`, `jains_fairness_index = 0.6549`, `background_completion_rate = 46.5%`, `starvation_incidents = 0`.
  - `weighted_fair_queuing`: `checkout_success_rate = 95.2%`, `jains_fairness_index = 0.9331`, `background_completion_rate = 48.9%`, `starvation_incidents = 0`.
  - All 5 scenarios (`steady`, `flash_sale`, `noisy_neighbour`, `high_priority_burst`, `gradual_drift`) and all 5 policies are reported in full without selective omission in `docs/PHASE_9_EXPERIMENT_RESULTS.md`.

---

## 5. Fairness and Starvation Validation

- **Jain's Fairness Index:** Calculated via `compute_jains_fairness` over per-class completion ratios $x_c = \text{completed}_c / \text{submitted}_c$ for all classes with $\text{submitted}_c > 0$.
- **Starvation Definition & Window:** In `experiments.py`, a starvation incident is counted whenever a dispatched request experiences `wait_ms > config.starvation_threshold_ms` (default `900 ms`) **or** an entire submitted class completes `0` requests by the end of the simulation window.

---

## 6. Request Lifecycle Validation

Verified via `backend/tests/test_scheduling.py` (`10/10` passed):
- **Anti-Spoofing:** Client `claimed_priority`, `claimed_class`, `X-Priority`, and `X-Request-Class` cannot elevate `/api/v1/browse` (`priority=40`) or unknown routes to `checkout` (`priority=100`); `spoofing_detected=True` is recorded.
- **Expiry Guard:** Requests past `deadline_ms` are pruned in `enqueue()`, `dispatch_for_caller()`, and `select_next_request()`, and never dispatched (verified by `test_expired_request_never_dispatched` and observed live when cold signal fetch exceeded `400 ms` prior to the ordering fix).
- **Bounded Capacity & Overload Deferral:** Queue depth never exceeds `max_queue_capacity`; `background` is deferred under overload and excess/over-retry requests are rejected with persisted `rejection_reason`.
- **Parallel Checkout DAG:** `execute_service_chain("checkout", execution_mode="simulated_chain")` executes `payment` and `shipping` concurrently in `ThreadPoolExecutor` (`parallel_group="checkout-settlement"`) before `order` and `notification`.
- **Idempotency & Concurrency:** `ThreadPoolExecutor` tests confirm `check_and_register_idempotency` claims a shared key once (`1` winner, `15` duplicates reuse original `request_id`).

---

## 7. Fixes Implemented

1. **[backend/app/scheduling/service.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/scheduling/service.py):** Added thread-safe 10-second TTL cache on `_gather_phase5_to_8_signals(db)` and moved signal refresh **before** `classify_request()` so `queue_wait_ms` measures actual queue wait (`0.12 ms` mean vs `866.93 ms` prior).
2. **[backend/app/scheduling/tracer.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/scheduling/tracer.py):** Added pooled `_LIVE_HTTP_CLIENT = httpx.Client(timeout=8.0)` for `_execute_live_gateway` to eliminate per-request TCP handshake overhead.
3. **[backend/app/scheduling/queue_manager.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/scheduling/queue_manager.py):** Added `dispatch_for_caller()` for atomic caller-specific dequeue without dropping peer requests, and changed `queue_backend` label from `"redis"` to `"redis_idem_local_queue"` to reflect single-process queue storage accurately.
4. **[backend/tests/test_scheduling.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/tests/test_scheduling.py):** Added `test_dispatch_for_caller_preserves_peers_and_honest_queue_backend`.

---

## 8. New Tests and Exact Results

- `backend\.venv\Scripts\python.exe -m ruff check backend`: **Passed** (`All checks passed!`).
- `backend\.venv\Scripts\python.exe -m pytest backend -v`: **43/43 passed** (`123.56s`), including all 11 tests in `backend/tests/test_scheduling.py` (`test_dispatch_for_caller_preserves_peers_and_honest_queue_backend` and `test_live_gateway_failure_classification_and_estimated_trace`) plus all Phases 1–8 regression & live Kind tests.
- `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services/ecommerce`): **4/4 passed** (`0.99s`).

---

## 9. Remaining Limitations

1. **Single-Instance Queue Scope:** `BoundedRequestQueueManager` is process-local (`RLock`); multi-worker Uvicorn (`--workers > 1`) or multi-replica control-plane pods would require migrating queue storage to Redis Lists/Sorted Sets with Lua atomic pop.
2. **Gateway Per-Hop Timestamps Absent:** `services/ecommerce` Gateway returns `step`, `service`, and `pod` without per-hop `duration_ms`; live per-hop span durations remain equal-split approximations of total measured `service_exec_ms`.
3. **Cart/Stock Replenishment in Repeated Live Checkouts:** Repeated live `/api/checkout` runs against a single `usr-001` cart/inventory state encounter `10–16.67%` failed checkouts once cart/stock is consumed unless replenished between requests.

---

## 10. Git Commit Hash

Recorded in Git immediately following this audit report (`git log -n 1`).
