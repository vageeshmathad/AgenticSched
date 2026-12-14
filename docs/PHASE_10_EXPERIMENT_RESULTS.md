# Phase 10 — Experiment Results (Mocked vs. Live Kind)

## 1. Isolated Mocked Kubernetes Tests (`backend/tests/test_execution.py`)
- `test_rbac_spoofing_viewer_and_arbitrary_command_blocked`: Verified `401` on `X-Actor-Role` spoofing, `403` on `viewer`, `422` on extra `kubectl_cmd`, and `403` on unlisted `redis`.
- `test_execution_guardrails_mocked_k8s`: Verified stale recommendation rejection, unapproved/expired/tampered plan blocking, failed rollout reporting (`status="failed"`), idempotency key deduplication (`scale_calls == 1`), and rollback `2 -> 1`.

## 2. Live Kind Cluster Execution (`kind-agenticsched`, `ecommerce/recommendation`)
1. **API & Browser Run (`run_p10_live.py`, `op-phase10-demo`):**
   - Created plan `eplan-f9108d1c` (`1 -> 2` replicas, `16/16` checks passed, `plan_hash=70679214a9e4...`).
   - Approved & executed run `erun-4c792180`: `status="succeeded"`, confirmed live `desired_replicas=2, available_replicas=2, ready_replicas=2, generation=8, observed_generation=8`, post-execution Phase 9 metrics (`98.81%` checkout SLA compliance, `258.21 ms` P95).
   - Proposed & approved rollback `erb-f033754b`: `status="succeeded"`, `"Rolled back recommendation to 1 replicas (confirmed=True)."`.
2. **Pytest Live Kind Integration (`test_live_kind_controlled_scale_and_rollback`):**
   - Verified end-to-end scale `1 -> 2`, live pod availability, rollback `2 -> 1`, and restoration of original replica count.
