# Phase 8 — Scenario Decision Policies

All thresholds are persisted in SQLite (`agent_policies`) and cannot be altered by an LLM.

| Scenario | CPU High % | Mem High % | Latency SLA Ratio | Intf Threshold | Max Migrations | Proposal TTL (s) | Policy Behavior |
|---|---|---|---|---|---|---|---|
| `steady` | `75.0%` | `80.0%` | `0.85` | `0.25` | `4` | `900` | Prefer stable placement, avoid unnecessary replica churn, minimize migration cost. |
| `flash_sale` | `65.0%` | `78.0%` | `0.70` | `0.22` | `25` | `300` | Inspect predicted flash-sale demand, protect checkout capacity, invoke optimization, verify headroom. |
| `noisy_neighbour` | `70.0%` | `78.0%` | `0.80` | `0.20` | `16` | `600` | Inspect Phase 5 interference matrix, isolate contended critical chains from background workers. |
| `high_priority_burst` | `68.0%` | `78.0%` | `0.72` | `0.20` | `25` | `300` | Prioritize checkout and cart chains, preserve minimum service availability across critical hops. |
| `gradual_drift` | `72.0%` | `80.0%` | `0.80` | `0.25` | `20` | `600` | Inspect Phase 6 forecast trends for sustained drift pressure rather than single-sample noise. |
