# Phase 11 — Adaptive Policies & Approval Modes

## 1. Explicit Control Modes (`OrchestrationPolicyConfigOut`)
- `observe_only` **(Default):** Runs Stages 1–5 and records outcome with zero optimization or Kubernetes plan mutations.
- `recommendation_only`: Runs Stages 1–8 (through Phase 7/8 recommendation & validation) without creating Phase 10 execution plans.
- `human_approved_execution`: Creates a Phase 10 execution plan (`create_execution_plan`) only from an approved recommendation and requires explicit Phase 10 operator/admin JWT approval bound to `plan_hash`.
- Changing `control_mode` via `PUT /api/v1/orchestration/policies` requires a verified `operator` or `admin` Bearer JWT (`401`/`403` otherwise).

## 2. Trigger Types
Supports `periodic`, `workload`, `threshold`, `forecast`, `execution_verification`, and `manual` triggers with `idempotency_key` deduplication.
