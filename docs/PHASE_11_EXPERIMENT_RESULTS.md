# Phase 11 — 4-Strategy x 5-Scenario Experiment Results (Phase 11.2 Contention-Driven & Full Accounting)

- **Provenance:** `synthetic` (controlled discrete-event simulation over shared `WorkloadTraceItem` traces; `arrival_rps = 56.0`, `initial_workers = 4`, `max_workers = 6`, `request_count = 120`, `seeds = [42, 43, 44]`, `ddof = 1` sample standard deviation).
- **Contention-Driven Interference Model:** All four strategies use the identical `compute_contention_interference` formula (`1.0 + 0.15 * concurrent_busy / peer_slots + (0.05 + 0.40 * concurrent_bg / peer_slots if noisy_neighbour and class != background else 0)`). No strategy-specific interference constants exist.
- **Request-Level Accounting & SLA Denominator:**
  - `submitted = completed + dropped + expired + failed`
  - `checkout_success = completed["checkout"] / submitted["checkout"]`
  - `sla_viol = (checkout_sla_breach + expired["checkout"] + dropped["checkout"] + failed["checkout"]) / submitted["checkout"]`
  - `p95_ms` is reported over completed requests alongside `completion_rate = completed_total / submitted_total`, `dropped`, and `expired` counts.

## 5-Scenario x 4-Strategy Results (Mean ± Sample Std, `n=3`)

| Scenario | Strategy | Checkout Success | Completed P95 (ms) | Checkout SLA Viol | Fairness | Comp Rate (Drop/Exp) | Intf Score | Scaling / Osc / RB | Action Churn Proxy |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `steady` | `default_k8s` | 1.000 ± 0.000 | 70.32 ± 4.88 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.0835 | 0.0 / 0.0 / 0.0 | 1.000 |
| `steady` | `fixed_priority` | 1.000 ± 0.000 | 70.32 ± 4.88 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.0832 | 0.0 / 0.0 / 0.0 | 1.000 |
| `steady` | `optimization_no_agent` | 1.000 ± 0.000 | **67.91 ± 3.68** | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.0674 | 1.0 / 0.0 / 0.0 | 0.952 |
| `steady` | `full_adaptive_orchestration` | 1.000 ± 0.000 | 70.32 ± 4.88 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.0832 | 0.0 / 0.0 / 0.0 | 1.000 |
| `flash_sale` | `default_k8s` | 1.000 ± 0.000 | 188.21 ± 63.15 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1247 | 0.0 / 0.0 / 0.0 | 1.000 |
| `flash_sale` | `fixed_priority` | 1.000 ± 0.000 | 318.94 ± 158.69 | 0.0000 | 0.9968 | 0.9833 (0.0/2.0) | 0.1228 | 0.0 / 0.0 / 0.0 | 1.000 |
| `flash_sale` | `optimization_no_agent` | 1.000 ± 0.000 | **120.19 ± 61.46** | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1099 | 1.0 / 0.0 / 0.0 | 0.952 |
| `flash_sale` | `full_adaptive_orchestration` | 1.000 ± 0.000 | 338.64 ± 159.48 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1243 | 0.0 / 0.0 / 0.0 | 1.000 |
| `noisy_neighbour` | `default_k8s` | 1.000 ± 0.000 | 89.76 ± 6.40 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.2335 | 0.0 / 0.0 / 0.0 | 1.000 |
| `noisy_neighbour` | `fixed_priority` | 1.000 ± 0.000 | 90.64 ± 8.80 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.2322 | 0.0 / 0.0 / 0.0 | 1.000 |
| `noisy_neighbour` | `optimization_no_agent` | 1.000 ± 0.000 | **81.05 ± 2.24** | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1971 | 1.0 / 0.0 / 0.0 | 0.952 |
| `noisy_neighbour` | `full_adaptive_orchestration` | 1.000 ± 0.000 | 90.64 ± 8.80 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.2322 | 0.0 / 0.0 / 0.0 | 1.000 |
| `high_priority_burst` | `default_k8s` | 1.000 ± 0.000 | 141.45 ± 48.93 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1279 | 0.0 / 0.0 / 0.0 | 1.000 |
| `high_priority_burst` | `fixed_priority` | 1.000 ± 0.000 | 223.07 ± 107.31 | 0.0000 | 0.9997 | 0.9972 (0.0/0.3) | 0.1276 | 0.0 / 0.0 / 0.0 | 1.000 |
| `high_priority_burst` | `optimization_no_agent` | 1.000 ± 0.000 | **103.75 ± 4.14** | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1106 | 1.0 / 0.0 / 0.0 | 0.952 |
| `high_priority_burst` | `full_adaptive_orchestration` | 1.000 ± 0.000 | 226.53 ± 108.64 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1276 | 0.0 / 0.0 / 0.0 | 1.000 |
| `gradual_drift` | `default_k8s` | 1.000 ± 0.000 | 106.47 ± 12.84 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1186 | 0.0 / 0.0 / 0.0 | 1.000 |
| `gradual_drift` | `fixed_priority` | 1.000 ± 0.000 | 110.58 ± 16.50 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1190 | 0.0 / 0.0 / 0.0 | 1.000 |
| `gradual_drift` | `optimization_no_agent` | 1.000 ± 0.000 | **74.78 ± 1.22** | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1064 | 1.0 / 0.0 / 0.0 | 0.952 |
| `gradual_drift` | `full_adaptive_orchestration` | 1.000 ± 0.000 | 110.58 ± 16.50 | 0.0000 | 1.0000 | 1.000 (0.0/0.0) | 0.1190 | 0.0 / 0.0 / 0.0 | 1.000 |

## Honest Findings & Negative Results
1. **Proactive vs. Reactive Scaling:** Under `arrival_rps = 56.0` (`concurrency = 16`, `max_queue_capacity = 64`), queue fill never reached the `55%` reactive scale-up threshold (`35` queued items), so `full_adaptive_orchestration` performed `0.0` scaling actions while `optimization_no_agent` scaled `+1` worker up front and achieved the lowest P95 latency (`67.91`–`120.19 ms`) and lowest contention interference across all 5 scenarios.
2. **Overall P95 Trade-off:** `full_adaptive_orchestration` preserved `1.000` checkout success, `1.0000` Jain's fairness, and `0.0` expired requests (whereas `fixed_priority` expired `2.0` low-priority requests in `flash_sale` and `0.3` in `high_priority_burst`), at the cost of higher overall P95 latency across all classes (`338.64 ms` vs `188.21 ms` for `default_k8s` in `flash_sale`) due to prioritizing checkout ahead of background/browse work.
