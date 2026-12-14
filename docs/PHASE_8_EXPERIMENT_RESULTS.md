# Phase 8 — Live Kind Supervisor Execution Results

**Environment:** Live 4-node Kind cluster (`agenticsched`) + Prometheus (`31/31` targets UP) + Deterministic Fallback Mode (`llm_provider="rule_fallback"`, `llm_key_configured=False`).

| Scenario | Decision ID | Mode | Situation Detected | Evidence Confidence | Recommendation Action | Validation | Checkout Est (ms) | Replicas | Migs | Tools Executed |
|---|---|---|---|---|---|---|---|---|---|---|
| `steady` | `dec-80bb7213` | `deterministic_fallback` | `service_degradation` | `low_evidence` | `scale_and_rebalance` | `11/11` | `154.81` | `17` | `3` | `7` |
| `noisy_neighbour` | `dec-85068731` | `deterministic_fallback` | `service_degradation` | `low_evidence` | `reduce_interference` | `11/11` | `169.85` | `27` | `10` | `7` |
| `gradual_drift` | `dec-f26f0b4f` | `deterministic_fallback` | `service_degradation` | `low_evidence` | `scale_and_rebalance` | `11/11` | `204.99` | `29` | `10` | `7` |
| `high_priority_burst` | `dec-07c02d45` | `deterministic_fallback` | `service_degradation` | `moderate_evidence` | `protect_checkout` | `11/11` | `649.83` | `28` | `13` | `7` |
| `flash_sale` | `dec-80016ca2` | `deterministic_fallback` | `service_degradation` | `moderate_evidence` | `protect_checkout` | `11/11` | `390.32` | `36` | `17` | `7` |

- **RBAC Enforcement Verified Live:** `POST /approve` with `X-Actor-Role: viewer` returned **HTTP `403`**; `POST /approve` with `X-Actor-Role: operator` succeeded with **HTTP `200`** (`status="approved"`).
- **UI Inspection Decision:** `dec-fb1acb2e` / `rec-1a50ace7` (`awaiting_review`, `opt-011de4a0`, `24` Pareto solutions, `11/11` guardrails passed) captured in `phase8-agentic-top.png` and `phase8-agentic-full.png`.
