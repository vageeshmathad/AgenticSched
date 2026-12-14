# Phase 11 — Experimental Validation Results (Phase 11.1 Corrected)

## 1. Corrected Experimental Methodology (`provenance="synthetic"`)
- **Identical Workload Traces:** For each `(scenario, seed)`, `generate_workload_trace` produces a single immutable `WorkloadTraceItem` sequence (identical arrival timestamps, request classes, priorities, SLA deadlines, and `base_service_ms` samples) shared by all 4 strategies (`default_k8s`, `fixed_priority`, `optimization_no_agent`, `full_adaptive_orchestration`).
- **Separated Arrival Rate & Capacity:** `arrival_rps = concurrency * 3.5` is independent of initial worker pool size (`initial_workers = 4`, `max_workers = 6`).
- **Event-Derived Metrics:** `resource_efficiency_score` (`busy_ms / total_available_ms`), `interference_score` (`mean(actual_exec / base_exec - 1)`), `scaling_actions_count`, `execution_overhead_ms`, `stability_score` (`1 / (1 + rollbacks + 0.05 * scaling)`), and `rollback_count` are derived from simulation events.
- **Standard Deviation Convention:** Sample standard deviation (`ddof=1` across `repeat_seeds = 3`).

## 2. 5-Scenario x 4-Strategy Benchmark (`request_count=160`, `concurrency=20`, `seed=42`, `repeat_seeds=3`)

| Scenario (`Experiment ID`) | Strategy | Checkout Success | P95 Latency (ms) | Jain's Fairness | Starvation | Stability |
|---|---|---:|---:|---:|---:|---:|
| `steady` (`oexp-fb0d544a`) | `default_k8s` | 100.0±0.0% | 64.6±1.6 | 1.0000 | 0.0 | 1.00 |
| `steady` (`oexp-fb0d544a`) | `fixed_priority` | 100.0±0.0% | 64.3±1.9 | 1.0000 | 0.0 | 1.00 |
| `steady` (`oexp-fb0d544a`) | `optimization_no_agent` | 100.0±0.0% | 63.8±1.2 | 1.0000 | 0.0 | 0.95 |
| `steady` (`oexp-fb0d544a`) | `full_adaptive_orchestration` | 100.0±0.0% | 64.3±1.9 | 1.0000 | 0.0 | 1.00 |
| `flash_sale` (`oexp-ea3aa04f`) | `default_k8s` | 100.0±0.0% | 248.8±34.5 | 0.9991 | 0.0 | 1.00 |
| `flash_sale` (`oexp-ea3aa04f`) | `fixed_priority` | 100.0±0.0% | 349.8±56.1 | 0.9954 | 0.0 | 1.00 |
| `flash_sale` (`oexp-ea3aa04f`) | `optimization_no_agent` | 100.0±0.0% | 195.0±30.3 | 1.0000 | 0.0 | 0.95 |
| `flash_sale` (`oexp-ea3aa04f`) | `full_adaptive_orchestration` | 100.0±0.0% | 340.4±27.5 | 1.0000 | 0.0 | 0.98 |
| `noisy_neighbour` (`oexp-bc1e06a5`) | `default_k8s` | 100.0±0.0% | 88.2±7.8 | 1.0000 | 0.0 | 1.00 |
| `noisy_neighbour` (`oexp-bc1e06a5`) | `fixed_priority` | 100.0±0.0% | 85.9±8.2 | 1.0000 | 0.0 | 1.00 |
| `noisy_neighbour` (`oexp-bc1e06a5`) | `optimization_no_agent` | 100.0±0.0% | 74.4±0.7 | 1.0000 | 0.0 | 0.95 |
| `noisy_neighbour` (`oexp-bc1e06a5`) | `full_adaptive_orchestration` | 100.0±0.0% | 79.5±5.5 | 1.0000 | 0.0 | 1.00 |
| `high_priority_burst` (`oexp-ae4b2fe2`) | `default_k8s` | 100.0±0.0% | 196.3±76.5 | 1.0000 | 0.0 | 1.00 |
| `high_priority_burst` (`oexp-ae4b2fe2`) | `fixed_priority` | 100.0±0.0% | 307.9±193.7 | 0.9837 | 0.0 | 1.00 |
| `high_priority_burst` (`oexp-ae4b2fe2`) | `optimization_no_agent` | 100.0±0.0% | 158.9±58.6 | 1.0000 | 0.0 | 0.95 |
| `high_priority_burst` (`oexp-ae4b2fe2`) | `full_adaptive_orchestration` | 100.0±0.0% | 356.9±197.5 | 1.0000 | 0.0 | 1.00 |
| `gradual_drift` (`oexp-a4bc437e`) | `default_k8s` | 100.0±0.0% | 131.8±44.1 | 1.0000 | 0.0 | 1.00 |
| `gradual_drift` (`oexp-a4bc437e`) | `fixed_priority` | 100.0±0.0% | 181.0±92.9 | 1.0000 | 0.0 | 1.00 |
| `gradual_drift` (`oexp-a4bc437e`) | `optimization_no_agent` | 100.0±0.0% | 76.4±3.2 | 1.0000 | 0.0 | 0.95 |
| `gradual_drift` (`oexp-a4bc437e`) | `full_adaptive_orchestration` | 100.0±0.0% | 181.6±98.8 | 1.0000 | 0.0 | 1.00 |

## 3. Honest Analysis of Positive & Negative Findings
- **Strengths of Full Adaptive Orchestration:** Achieves `100.0%` checkout completion and `1.0000` Jain's fairness across all 5 scenarios (`fixed_priority` drops fairness to `0.9837` in `high_priority_burst`), avoids unnecessary scaling in `steady` (`stability=1.00`), and reduces `noisy_neighbour` P95 from `88.2 ms` (`default_k8s`) to `79.5 ms`.
- **Negative P95 Latency Finding:** In `flash_sale` (`340.4 ms` vs `195.0 ms`) and `high_priority_burst` (`356.9 ms` vs `158.9 ms`), `optimization_no_agent` achieves lower overall P95 because it pre-scales `+1` worker at `t=0` and uses WFQ without holding lower-priority requests as long as `adaptive_priority`. This trade-off is preserved without tuning.
