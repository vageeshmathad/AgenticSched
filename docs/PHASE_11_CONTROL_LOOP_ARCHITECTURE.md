# Phase 11 — Closed-Loop Control Architecture

## 1. 15-Stage Orchestration Lifecycle (`backend/app/orchestration/loop.py`)
`run_closed_loop_cycle` and `evaluate_cycle_post_execution` coordinate Phases 4–10 across 15 persisted stages (`OrchestrationCycleRecord`):
1. `observe` (Phase 4 Monitoring + Phase 9 Scheduler snapshot)
2. `detect_condition` (Stability & hysteresis check via `check_stability_guards`)
3. `predict_workload` (Phase 6 Forecasting)
4. `assess_interference` (Phase 5 Interference matrix)
5. `evaluate_scheduling` (Phase 9 active policy & checkout SLA compliance)
6. `run_optimization` (Phase 7 via Phase 8 `run_decision_cycle`)
7. `generate_recommendation` (Phase 8 `AgentRecommendationRecord`)
8. `validate_constraints` (Phase 8 11-point validation)
9. `create_execution_plan` (Phase 10 SHA-256 plan creation when `human_approved_execution` & approved rec)
10. `obtain_human_approval` (Phase 10 HS256 JWT RBAC gate)
11. `execute_approved_actions` (Phase 10 `ExecutionRunRecord`)
12. `verify_k8s_state` (Live Deployment generation & pod readiness)
13. `measure_post_performance` (Post-execution Phase 9 metrics)
14. `compare_pre_post` (Pre/post delta + >20% workload confounder detection)
15. `record_outcome` (Immutable cycle persistence)

## 2. Crash & Restart Recovery
`recover_interrupted_cycles(db)` automatically transitions any left-over `status="running"` cycles to `"interrupted"` on overview/cycle entry.
