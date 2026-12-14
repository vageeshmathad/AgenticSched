# Phase 11 — Oscillation & Stability Analysis (Phase 11.2)

## 1. Mathematical Stability Guards (`backend/app/orchestration/stability.py`)
Let $t_{\text{last}}$ be the start time of the most recent active/completed cycle, $N_{\text{1h}}$ the number of execution-plan actions in the past 3600 seconds, and $L_{\text{obs}}$ the observed P95 latency:

1. **Lease-Based Active Cycle Protection:** Active cycles maintain `last_heartbeat_at` and `lease_expires_at = t + 120s` (`STALE_CYCLE_LEASE_SEC = 120`). `recover_interrupted_cycles` marks a `"running"` cycle as `"interrupted"` **only** when `lease_expires_at <= now`, preventing dashboard refreshes (`GET /orchestration/overview`) from interrupting live cycles.
2. **Concurrency Bound:** $|\text{running}| < \text{max\_concurrent\_cycles}$ (default `1`).
3. **Cooldown Guard:** $t - t_{\text{last}} \ge \text{cooldown\_sec}$ (default `30s`), else `skipped_cooldown`.
4. **Hourly Action Budget:** $N_{\text{1h}} < \text{max\_actions\_per\_hour}$ (default `6`).
5. **Steady-State Hysteresis:** For `scenario == "steady"`, if $L_{\text{obs}} < 600.0 - \Delta L_{\text{hyst}}$ (default $\Delta L_{\text{hyst}} = 40\text{ ms}$, band $560\text{ ms}$), skip unnecessary actuation (`skipped_hysteresis`).
6. **Workload Confounder Guard:** In `evaluate_cycle_post_execution`, if $|\text{reqs}_{\text{post}} - \text{reqs}_{\text{pre}}| / \text{reqs}_{\text{pre}} > 0.20$, `workload_confounder_detected = True` warns against attributing latency changes solely to scaling.

## 2. Simulated Oscillation, Rollback & Action Churn Proxy (`experiments.py`)
- `simulate_strategy_on_trace` models reactive scale-up (`fill >= 0.55`, cooldown `500 ms`), hysteresis scale-down (`fill <= 0.15`, cooldown `700 ms`), direction-reversal `oscillation_events`, and post-scale SLA-breach `rollbacks` (`post_scale_breaches >= 3`).
- The reported `stability_score` (`Action Churn Proxy` in the UI) is explicitly defined as:
  $$\text{ActionChurnProxy} = \frac{1}{1 + \text{rollbacks} + 0.05 \cdot \text{scaling\_actions} + 0.25 \cdot \text{oscillation\_events}}$$
  It is a bounded action-churn proxy derived from simulator events, not a claim of live Kubernetes cluster stability.
