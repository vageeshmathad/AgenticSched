# Phase 11 — Closed-Loop Control Architecture (Phase 11.2 Hardened)

## 1. Atomic Cycle Reservation, Lease Liveness & Scope
- `run_closed_loop_cycle` acquires a process-local `threading.Lock()` (`_ORCH_LOCK`), checks `idempotency_key`, checks active `"running"` rows against `max_concurrent_cycles`, and persists `OrchestrationCycleRecord(status="running")` with `last_heartbeat_at` and `lease_expires_at = now + STALE_CYCLE_LEASE_SEC (120s)` **before** executing Stage 1 (`observe`).
- `touch_cycle_heartbeat(db, rec)` refreshes `last_heartbeat_at` and extends `lease_expires_at` at persisted stage checkpoints (`observe`, `evaluate_scheduling`).
- **Concurrency Scope Limitation:** `_ORCH_LOCK` + SQLite row reservation + lease liveness guarantee atomic concurrency control and safe stale-cycle recovery within a **single** FastAPI/Uvicorn process; multi-worker or multi-pod deployments would require PostgreSQL `SELECT ... FOR UPDATE` or a Redis distributed lock.

## 2. Incremental Stage Persistence & Honest Statuses
- `stages_json` is persisted incrementally after `observe`, `evaluate_scheduling`, `validate_constraints`, and `create_execution_plan`.
- `recover_interrupted_cycles(db)` recovers **only** `"running"` rows whose `lease_expires_at <= now`, preserving `stages_json` and `execution_plan_id` and never auto-replaying Kubernetes execution actions.
- Cycle terminal statuses strictly match executed stages:
  - `completed_observe_only`: Stages 1–5 completed, 6–14 skipped, 15 completed.
  - `completed_recommendation_only`: Stages 1–8 completed, 9–14 skipped, 15 completed.
  - `awaiting_approval`: Stages 1–10 completed/awaiting Phase 10 RBAC approval, 11–15 pending.
  - `completed`: Full execution and post-execution evaluation completed.
  - `interrupted`: Recovered after lease expiration without auto-replaying any execution action.

## 3. Human-Approval Boundary
- `POST /api/v1/orchestration/cycles/run` enforces verified `operator`/`admin` HS256 Bearer JWT (`401`/`403`, ignoring `X-Actor-Role`) whenever `control_mode == "human_approved_execution"`, and never bypasses Phase 10 `plan_hash` approval or `/api/v1/execution/plans/{id}/execute`.
