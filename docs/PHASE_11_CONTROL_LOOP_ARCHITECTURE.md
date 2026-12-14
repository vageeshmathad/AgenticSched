# Phase 11 — Closed-Loop Control Architecture (Phase 11.1 Hardened)

## 1. Atomic Cycle Reservation & Scope
- `run_closed_loop_cycle` acquires a process-local `threading.Lock()` (`_ORCH_LOCK`), checks `idempotency_key`, checks active `"running"` rows against `max_concurrent_cycles`, and persists `OrchestrationCycleRecord(status="running")` **before** executing Stage 1 (`observe`).
- **Concurrency Scope Limitation:** `_ORCH_LOCK` + SQLite row reservation guarantees atomic concurrency control within a **single** FastAPI/Uvicorn process; multi-worker or multi-pod deployments would require PostgreSQL `SELECT ... FOR UPDATE` or a Redis distributed lock.

## 2. Incremental Stage Persistence & Honest Statuses
- `stages_json` is persisted incrementally after `observe`, `evaluate_scheduling`, `validate_constraints`, and `create_execution_plan`.
- Cycle terminal statuses strictly match executed stages:
  - `completed_observe_only`: Stages 1–5 completed, 6–14 skipped, 15 completed.
  - `completed_recommendation_only`: Stages 1–8 completed, 9–14 skipped, 15 completed.
  - `awaiting_approval`: Stages 1–10 completed/awaiting Phase 10 RBAC approval, 11–15 pending.
  - `completed`: Full execution and post-execution evaluation completed.
  - `interrupted`: Recovered after crash/restart without auto-replaying any execution action.

## 3. Human-Approval Boundary
- `POST /api/v1/orchestration/cycles/run` enforces verified `operator`/`admin` HS256 Bearer JWT (`401`/`403`, ignoring `X-Actor-Role`) whenever `control_mode == "human_approved_execution"`, and never bypasses Phase 10 `plan_hash` approval or `/api/v1/execution/plans/{id}/execute`.
