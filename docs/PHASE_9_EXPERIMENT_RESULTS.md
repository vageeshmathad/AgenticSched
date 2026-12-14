# Phase 9 — Experiment Results

## 1. Live Kind Gateway Execution (`execution_mode="live_gateway"`)
Executed against the live 4-node Kind cluster (`http://127.0.0.1:8080`) via `POST /api/v1/scheduling/requests/submit`:
- **Live Checkout (`POST /api/checkout`):** `status="completed"`, `provenance="actual"`, `end_to_end_ms=1658.38 ms`, `spans=8` (`gateway -> cart -> inventory -> pricing -> (payment_parallel || shipping_parallel) -> order -> notification`).
- **Live Spoofed Browse (`GET /api/browse` with `claimed_priority=100, claimed_class="checkout"`):** `status="completed"`, `request_class="browse"`, `priority=40`, `spoofing_detected=True` (client priority claim blocked and logged).

## 2. Seeded 5-Scenario x 5-Policy Benchmark (`provenance="synthetic"`)
Configuration: `request_count=200`, `concurrency=24`, `seed=42`, `repeat_seeds=3` (mean across 3 seeded runs).

| Scenario (Experiment ID) | Policy | Mean (ms) | P95 (ms) | Checkout Success | Bg Completion | Starvation | Jain's Fairness |
|---|---|---|---|---|---|---|---|
| `steady` (`sexp-41186fc9`) | `fifo` | 98.3 | 180.1 | 100.0% | 100.0% | 0 | 1.0000 |
| `steady` (`sexp-41186fc9`) | `strict_priority` | 84.7 | 298.6 | 100.0% | 100.0% | 0 | 1.0000 |
| `steady` (`sexp-41186fc9`) | `weighted_fair_queuing` | 93.1 | 300.6 | 100.0% | 100.0% | 0 | 1.0000 |
| `steady` (`sexp-41186fc9`) | `earliest_deadline_first` | 71.5 | 298.4 | 100.0% | 100.0% | 0 | 1.0000 |
| `steady` (`sexp-41186fc9`) | `adaptive_priority` | 82.8 | 276.6 | 100.0% | 100.0% | 0 | 1.0000 |
| `flash_sale` (`sexp-48d40d50`) | `fifo` | 211.1 | 361.3 | 89.6% | 82.3% | 0 | 0.9612 |
| `flash_sale` (`sexp-48d40d50`) | `strict_priority` | 136.2 | 416.3 | 94.8% | 53.6% | 0 | 0.8049 |
| `flash_sale` (`sexp-48d40d50`) | `weighted_fair_queuing` | 206.8 | 390.8 | 99.0% | 48.9% | 0 | 0.9416 |
| `flash_sale` (`sexp-48d40d50`) | `earliest_deadline_first` | 190.5 | 532.1 | 99.5% | 68.1% | 0 | 0.9784 |
| `flash_sale` (`sexp-48d40d50`) | `adaptive_priority` | 220.6 | 444.1 | 94.2% | 42.8% | 0 | 0.9146 |
| `noisy_neighbour` (`sexp-9b88b4f7`) | `fifo` | 237.9 | 413.6 | 100.0% | 92.9% | 0 | 0.9344 |
| `noisy_neighbour` (`sexp-9b88b4f7`) | `strict_priority` | 201.7 | 740.3 | 100.0% | 91.1% | 0 | 0.9965 |
| `noisy_neighbour` (`sexp-9b88b4f7`) | `weighted_fair_queuing` | 204.8 | 733.0 | 100.0% | 87.8% | 0 | 0.9959 |
| `noisy_neighbour` (`sexp-9b88b4f7`) | `earliest_deadline_first` | 195.5 | 743.0 | 100.0% | 98.0% | 0 | 0.9998 |
| `noisy_neighbour` (`sexp-9b88b4f7`) | `adaptive_priority` | 205.3 | 748.8 | 100.0% | 89.8% | 0 | 0.9973 |
| `high_priority_burst` (`sexp-e8c4756d`) | `fifo` | 218.7 | 365.7 | 86.6% | 81.8% | 0 | 0.9608 |
| `high_priority_burst` (`sexp-e8c4756d`) | `strict_priority` | 142.8 | 385.9 | 93.4% | 46.5% | 0 | 0.6549 |
| `high_priority_burst` (`sexp-e8c4756d`) | `weighted_fair_queuing` | 218.5 | 403.3 | 95.2% | 48.9% | 0 | 0.9331 |
| `high_priority_burst` (`sexp-e8c4756d`) | `earliest_deadline_first` | 209.8 | 561.8 | 99.1% | 66.0% | 1 | 0.9713 |
| `high_priority_burst` (`sexp-e8c4756d`) | `adaptive_priority` | 231.3 | 469.5 | 88.9% | 42.8% | 0 | 0.8996 |
| `gradual_drift` (`sexp-0b313d40`) | `fifo` | 131.2 | 236.7 | 100.0% | 100.0% | 0 | 1.0000 |
| `gradual_drift` (`sexp-0b313d40`) | `strict_priority` | 104.8 | 375.6 | 100.0% | 100.0% | 0 | 0.9984 |
| `gradual_drift` (`sexp-0b313d40`) | `weighted_fair_queuing` | 111.5 | 377.1 | 100.0% | 100.0% | 0 | 1.0000 |
| `gradual_drift` (`sexp-0b313d40`) | `earliest_deadline_first` | 93.0 | 363.1 | 100.0% | 100.0% | 0 | 1.0000 |
| `gradual_drift` (`sexp-0b313d40`) | `adaptive_priority` | 110.4 | 357.0 | 100.0% | 100.0% | 0 | 1.0000 |
