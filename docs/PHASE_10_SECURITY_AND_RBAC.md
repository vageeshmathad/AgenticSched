# Phase 10 — Security, RBAC, and Guardrails

## 1. Authentication & Authorization
- All mutating Phase 10 endpoints (`/api/v1/execution/plans`, `/approve`, `/reject`, `/cancel`, `/execute`, `/runs/{id}/rollback`, `/rollbacks/{id}/{action}`, `/policies`) enforce `require_reviewer_actor` from `backend/app/core/auth.py`.
- Client-supplied `X-Actor-Role` headers are ignored; identity and role are extracted exclusively from verified HS256 Bearer JWTs.
- Only `operator` and `admin` roles are authorized; `viewer` / `student` tokens receive HTTP `403`, and missing/tampered/expired tokens receive HTTP `401`.

## 2. Narrowly-Scoped Kubernetes RBAC (`infra/k8s/execution-rbac.yaml`)
Applied to `kind-agenticsched` (`ecommerce` namespace):
- `ServiceAccount`: `agenticsched-executor`
- `Role`: `agenticsched-executor-role` granting only `get`, `list`, `patch`, `update` on `apps/deployments` and `apps/deployments/scale`, plus `get`, `list` on `apps/replicasets`, `pods`, and `resourcequotas`.

## 3. Verified Negative Guardrails (`backend/tests/test_execution.py`)
1. Unapproved plan cannot execute (`409 plan_not_approved`).
2. Expired plan cannot execute (`409 plan_expired`).
3. Modifying plan after approval invalidates approval via SHA-256 `plan_hash` mismatch (`409 approval_invalidated`).
4. `viewer` role cannot create/approve/execute plans (`403`).
5. `X-Actor-Role: admin` without valid JWT is rejected (`401`).
6. Unlisted deployment (`redis`) is blocked (`403 forbidden_target`).
7. Extra/arbitrary command fields (`kubectl_cmd`) are rejected by Pydantic `extra="forbid"` (`422`).
8. Failed/timed-out rollouts are marked `failed`, never `succeeded`.
9. Stale/expired recommendations or `current_replicas` mismatches are rejected (`409 stale_recommendation`).
10. Failed pre-execution validation blocks approval and execution.
