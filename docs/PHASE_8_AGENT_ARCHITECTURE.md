# Phase 8 — Agentic AI Supervisor Architecture

**Module:** `backend/app/agent/`  
**Mode:** Explainable, Guardrailed Supervisory Layer (Proposal-Only; Zero Direct Cluster Mutation)

---

## 1. Decision Lifecycle Diagram

```
+----------------------+
| 1. Observation Layer | -> Probes Kubernetes API, Prometheus, Workloads,
|    (observer.py)     |    Phase 5 Interference, Phase 6 Forecasts
+----------+-----------+    (Missing metrics remain None / Unavailable)
           |
           v
+----------------------+
| 2. Situation &       | -> Deterministic rules classify 12 operational states
|    Evidence Engine   |    and 4 evidence levels (high/moderate/low/insufficient)
+----------+-----------+
           |
           v
+----------------------+
| 3. Planning &        | -> Optional LLM advisory (JSON-validated, injection-hardened)
|    Policy Selection  |    OR Deterministic Fallback Policy (policies.py)
+----------+-----------+
           |
           v
+----------------------+
| 4. Whitelisted Tool  | -> Strictly 11 Pydantic-validated read/optimize tools
|    Execution         |    (Rejects shell, SQL, Python exec, K8s writes)
+----------+-----------+
           |
           v
+----------------------+
| 5. Guardrail         | -> 11 deterministic checks (feasibility, CPU/Mem headroom,
|    Validator         |    worker availability, checkout protection, TTL, budget)
+----------+-----------+
           |
           v
+----------------------+
| 6. Human Review      | -> RBAC-gated (operator/admin) Approve/Reject audit log
|    (Proposal-Only)   |    (403 for viewer/guest; 422 for expired/infeasible)
+----------------------+
```

---

## 2. Deterministic Policies vs LLM Advisory Separation

| Capability | Deterministic Supervisor (`deterministic_fallback`) | Optional LLM Advisory (`llm_assisted`) |
|---|---|---|
| Operational Thresholds (`CPU%`, `Mem%`, `SLA`) | Owned exclusively by `AgentPolicyRecord` | Read-only context; **cannot** redefine |
| Situation & Evidence Classification | Deterministic rules in `observer.py` | Explained in narrative only |
| Numeric Optimization & Constraints | Owned exclusively by Phase 7 NSGA-II / HiGHS MILP | **Cannot** alter numbers or override feasibility |
| Tool Execution | Whitelisted 11 read/optimize tools in `tools.py` | May suggest tool subset; validated against allowlist |
| Cluster Mutation | **Disabled** in Phase 8 | **Forbidden** |
| Fallback Behavior | Always available offline with zero API keys | Auto-reverts cleanly on missing key, timeout, or bad JSON |
