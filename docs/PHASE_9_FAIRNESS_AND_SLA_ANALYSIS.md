# Phase 9 — Fairness and SLA Analysis

## 1. Jain's Fairness Index
Computed per `compute_jains_fairness` in `backend/app/scheduling/experiments.py` over per-class completion ratios $x_i$:
$$J(x) = \frac{(\sum_{i=1}^n x_i)^2}{n \sum_{i=1}^n x_i^2}$$

## 2. Key Empirical Observations
- **Strict Priority Fairness Drop Under Burst:** In `high_priority_burst` (`sexp-e8c4756d`), `strict_priority` protects checkout (`93.4%` vs `86.6%` FIFO) but degrades Jain's Fairness Index to `0.6549` because lower-priority classes lose service share.
- **WFQ & EDF Checkout Protection Without Fairness Collapse:** In `flash_sale` (`sexp-48d40d50`), `weighted_fair_queuing` achieves `99.0%` checkout success with `0.9416` fairness, and `earliest_deadline_first` reaches `99.5%` checkout success with `0.9784` fairness (though `edf` exhibits `1` starvation incident in `high_priority_burst`).
- **Adaptive Priority Trade-off:** `adaptive_priority` avoids starvation incidents (`0` across all 5 scenarios) and maintains `0.8996`–`1.0000` fairness, while leaving room for Phase 10 replica-scaling integration when arrival concurrency exceeds single-pod capacity.
- **Live Port-Forwarded Latency Note:** Live `http://127.0.0.1:8080` checkout (`1658.38 ms`) exceeds the `600 ms` target SLA due to Kind port-forward + 8-hop Python HTTP overhead, which the UI and API honestly report as `SLA Missed` (`0.0%` compliance on live samples).
