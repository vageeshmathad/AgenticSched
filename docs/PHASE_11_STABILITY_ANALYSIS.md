# Phase 11 — Oscillation & Stability Analysis

## 1. Mathematical Stability Guards (`backend/app/orchestration/stability.py`)
Let $t_{\text{last}}$ be the start time of the most recent active/completed cycle, $N_{\text{1h}}$ the number of execution-plan actions in the past 3600 seconds, and $L_{\text{obs}}$ the observed P95 latency:

1. **Concurrency Bound:** $|\text{running}| < \text{max\_concurrent\_cycles}$ (default `1`).
2. **Cooldown Guard:** $t - t_{\text{last}} \ge \text{cooldown\_sec}$ (default `30s`), else `skipped_cooldown`.
3. **Hourly Action Budget:** $N_{\text{1h}} < \text{max\_actions\_per\_hour}$ (default `6`).
4. **Steady-State Hysteresis:** For `scenario == "steady"`, if $L_{\text{obs}} < 600.0 - \Delta L_{\text{hyst}}$ (default $\Delta L_{\text{hyst}} = 40\text{ ms}$, band $560\text{ ms}$), skip unnecessary actuation (`skipped_hysteresis`).
5. **Workload Confounder Guard:** In `evaluate_cycle_post_execution`, if $|\text{reqs}_{\text{post}} - \text{reqs}_{\text{pre}}| / \text{reqs}_{\text{pre}} > 0.20$, `workload_confounder_detected = True` warns against attributing latency changes solely to scaling.
