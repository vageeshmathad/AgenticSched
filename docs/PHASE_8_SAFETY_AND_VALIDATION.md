# Phase 8 — Safety Guardrails, Validation & Prompt-Injection Resistance

## 1. Whitelisted Tool Allowlist (`backend/app/agent/tools.py`)

Only **11** read-only and optimization-proposal tools exist:
- `get_cluster_status`, `get_node_metrics`, `get_service_metrics`, `get_workload_summary`, `get_service_chain_metrics`
- `get_forecast`, `get_interference_analysis`
- `run_optimization`, `get_optimization_result`, `compare_scheduling_candidates`, `validate_recommendation`

Every tool enforces `ConfigDict(extra="forbid")` on input arguments. Any unlisted tool (e.g. `kubectl_delete`, `exec_shell`, `run_sql`) is logged with `status="rejected"` and blocked.

## 2. Prompt-Injection Hardening (`llm_client.py`)

- External strings (operator notes, service/pod logs, errors) pass through `sanitize_untrusted_text`, stripping control characters and redacting injection directives (`ignore previous instructions`, `kubectl delete`, `rm -rf`, `drop table`, etc.).
- Telemetry sent to an optional LLM is fenced inside `<untrusted_telemetry>` tags and parsed strictly via `LlmStructuredOutput` (`extra="forbid"`). Malformed JSON or HTTP errors automatically trigger `deterministic_fallback`.

## 3. 11-Point Decision Validation Layer (`validator.py`)

Before any recommendation can reach `awaiting_review`, all 11 deterministic checks must pass:
1. `evidence_sufficiency` (`confidence != "insufficient_evidence"`)
2. `optimization_feasibility` (`feasible == True` and non-null Pareto recommendation)
3. `node_cpu_memory_limits` (all schedulable workers within `(1 - headroom_fraction)` cap)
4. `worker_node_availability` (zero replicas on control-plane or unready nodes)
5. `replica_bounds_and_dependencies` (`>= 1` replica per service)
6. `checkout_priority_protection` (`gateway`, `cart`, `inventory`, `pricing`, `payment`, `shipping`, `order` active)
7. `recommendation_freshness` (`age_sec <= policy.recommendation_ttl_sec`)
8. `data_provenance_honesty` (`data_provenance != "unavailable"`)
9. `sla_violation_check` (`sla_violation_rate <= 0.5`)
10. `migration_budget_check` (`total_migrations <= policy.max_migrations`)
11. `interference_coverage_check` (reports empirical % and unmeasured pair count transparently)

## 4. Human Review & RBAC Guardrails

- `POST /recommendations/{id}/approve` and `/reject` require `X-Actor-Role` in `{"operator", "admin"}` (`viewer`/`guest` return HTTP `403`).
- Expired (`expires_at < now`), infeasible (`feasible=False`), or unvalidated (`validation_passed=False`) recommendations cannot be approved (HTTP `422`).
- Approval logs `AgentReviewRecord` and `SystemAuditEvent` only — **never** mutating Kubernetes.
