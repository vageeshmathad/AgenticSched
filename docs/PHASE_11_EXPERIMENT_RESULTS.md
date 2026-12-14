# Phase 11 — Experimental Validation Results

## 1. 4-Strategy x 5-Scenario Seeded Benchmark (`provenance="synthetic"`)
Configuration: `request_count=160`, `concurrency=20`, `seed=42`, `repeat_seeds=3` (mean ± std across 3 seeded runs).

| Scenario (`Experiment ID`) | Strategy | Checkout Success | P95 Latency (ms) | Jain's Fairness | Starvation | Stability |
|---|---|---:|---:|---:|---:|---:|
| `steady` (`oexp-06a647e9`) | `default_k8s` | 100.0±0.0% | 79.2±8.2 | 1.0000 | 0.0 | 1.00 |
| `steady` (`oexp-06a647e9`) | `fixed_priority` | 100.0±0.0% | 102.9±24.2 | 1.0000 | 0.0 | 1.00 |
| `steady` (`oexp-06a647e9`) | `optimization_no_agent` | 100.0±0.0% | 246.2±56.0 | 1.0000 | 0.0 | 0.90 |
| `steady` (`oexp-06a647e9`) | `full_adaptive_orchestration` | 100.0±0.0% | 256.0±48.0 | 1.0000 | 0.0 | 0.96 |
| `flash_sale` (`oexp-a2c0352f`) | `default_k8s` | 99.4±0.9% | 329.4±32.0 | 0.9867 | 0.0 | 1.00 |
| `flash_sale` (`oexp-a2c0352f`) | `fixed_priority` | 99.4±0.9% | 410.2±67.7 | 0.9078 | 0.0 | 1.00 |
| `flash_sale` (`oexp-a2c0352f`) | `optimization_no_agent` | 97.5±1.8% | 390.6±3.1 | 0.9652 | 0.0 | 0.90 |
| `flash_sale` (`oexp-a2c0352f`) | `full_adaptive_orchestration` | 90.9±3.1% | 443.9±62.7 | 0.9609 | 0.0 | 0.96 |
| `noisy_neighbour` (`oexp-f14ae478`) | `default_k8s` | 100.0±0.0% | 301.0±56.2 | 0.9852 | 0.0 | 1.00 |
| `noisy_neighbour` (`oexp-f14ae478`) | `fixed_priority` | 100.0±0.0% | 489.3±134.4 | 1.0000 | 0.0 | 1.00 |
| `noisy_neighbour` (`oexp-f14ae478`) | `optimization_no_agent` | 100.0±0.0% | 636.9±70.7 | 0.9978 | 0.0 | 0.90 |
| `noisy_neighbour` (`oexp-f14ae478`) | `full_adaptive_orchestration` | 100.0±0.0% | 645.0±83.3 | 0.9956 | 0.0 | 0.96 |
| `high_priority_burst` (`oexp-e6f47842`) | `default_k8s` | 96.9±2.5% | 351.3±21.9 | 0.9848 | 0.0 | 1.00 |
| `high_priority_burst` (`oexp-e6f47842`) | `fixed_priority` | 99.0±1.5% | 410.6±83.4 | 0.8924 | 0.0 | 1.00 |
| `high_priority_burst` (`oexp-e6f47842`) | `optimization_no_agent` | 94.9±3.8% | 403.9±3.8 | 0.9599 | 0.0 | 0.90 |
| `high_priority_burst` (`oexp-e6f47842`) | `full_adaptive_orchestration` | 89.4±2.4% | 451.9±85.8 | 0.9415 | 0.0 | 0.96 |
| `gradual_drift` (`oexp-611d7f2f`) | `default_k8s` | 100.0±0.0% | 104.1±21.6 | 1.0000 | 0.0 | 1.00 |
| `gradual_drift` (`oexp-611d7f2f`) | `fixed_priority` | 100.0±0.0% | 164.4±58.0 | 1.0000 | 0.0 | 1.00 |
| `gradual_drift` (`oexp-611d7f2f`) | `optimization_no_agent` | 100.0±0.0% | 312.9±69.5 | 1.0000 | 0.0 | 0.90 |
| `gradual_drift` (`oexp-611d7f2f`) | `full_adaptive_orchestration` | 100.0±0.0% | 372.8±56.8 | 0.9997 | 0.0 | 0.96 |

*Honest Simulator Note:* In `run_seeded_policy_simulation`, increasing `eff_conc` (`1.25x` / `1.45x`) models higher arrival burst concurrency against a `min(concurrency, 6)` fixed worker pool, which explains why `optimization_no_agent` and `full_adaptive_orchestration` show higher simulated queue latency under burst load when worker replicas are held constant in the simulator.
