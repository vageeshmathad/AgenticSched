# Phase 9 — Request-Level Scheduling Architecture

## 1. Overview
Phase 9 introduces a request-level scheduling engine (`backend/app/scheduling/`) between incoming e-commerce API requests and downstream service-chain execution, without performing any autonomous Kubernetes infrastructure mutations (reserved for Phase 10).

## 2. Module Breakdown
- **Trusted Classifier (`backend/app/scheduling/classifier.py`):**
  - Maps normalized routes via `ROUTE_SPECS` (`/api/v1/checkout`, `/api/v1/cart`, `/api/v1/login`, `/api/v1/search`, `/api/v1/browse`, `/api/v1/background`) to server-enforced classes, priorities (`100` down to `10`), target SLAs (`600ms` for checkout), and queues (`q-critical`, `q-high`, `q-normal`, `q-background`).
  - Inspects `claimed_priority`, `claimed_class`, `X-Priority`, and `X-Request-Class` strictly to set `spoofing_detected=True` and ignore client priority elevation claims.
- **Policies (`backend/app/scheduling/policies.py`):**
  - Implements deterministic `select_next_request` for `fifo`, `strict_priority`, `weighted_fair_queuing` (`WfqState`), `earliest_deadline_first`, and `adaptive_priority`, filtering out cancelled and expired (`now_ms > deadline_ms`) envelopes.
- **Bounded Queue & Concurrency (`backend/app/scheduling/queue_manager.py`):**
  - `BoundedRequestQueueManager` (`queue_manager`) guards queue state with `threading.RLock()` and optional atomic Redis (`SET NX EX`) idempotency/snapshot mirroring when `SCHEDULER_REDIS_URL`/`REDIS_URL` is configured.
  - Enforces `max_queue_capacity`, `max_retries`, expiry pruning, and overload deferral (`background` deferred when `fill_ratio >= overload_threshold_ratio`).
- **DAG-Aware Tracer (`backend/app/scheduling/tracer.py`):**
  - `execute_service_chain` supports `simulated_chain` (using `ThreadPoolExecutor` for parallel `payment || shipping` settlement in `checkout` before `order` and `notification`) and `live_gateway` (dispatching real HTTP requests to `http://127.0.0.1:8080/api/*` and recording pod-level trace spans).
- **Persistence & API (`backend/app/models/scheduling.py`, `backend/app/api/routers/scheduling.py`):**
  - Persists `SchedulingRequestRecord`, `SchedulingDecisionRecord`, `SchedulingQueueSnapshotRecord`, `SchedulingExperimentRecord`, and `SchedulingMetricRecord`.
  - Exposes `/api/v1/scheduling/*` endpoints (`/status`, `/overview`, `/policies`, `/queue`, `/requests/submit`, `/requests/{id}`, `/requests/{id}/cancel`, `/requests/{id}/trace`, `/decisions`, `/experiments/run`, `/experiments`, `/experiments/compare`, `/fairness`).

## 3. Strict Phase Boundary
Phase 9 performs request-level classification, admission control, queueing, and routing only. Replica scaling, pod migration, and node affinity mutations are intentionally absent.
