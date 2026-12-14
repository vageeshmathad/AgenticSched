# Test & Verification Report

**Project:** Agentic AI-Driven Adaptive Service Chain Scheduling for Multi-User E-Commerce Workloads  
**Last Updated:** 2026-12-15

---

## Phase 11 — Adaptive Scheduling Orchestration Verification Results (incl. Phase 11.2 Audit)

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`) | `backend\.venv\Scripts\python.exe -m ruff check backend` | **Passed** (`All checks passed!`) | Clean across `orchestration/`, `models/orchestration.py`, `schemas/orchestration.py`, `routers/orchestration.py`, and `test_orchestration.py`. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 11.2 types, API client, hooks, and `OrchestrationPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`0.92s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit, Recovery & Live Integration) | Full Backend + Live Kind + Phase 11.2 Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **55/55 Passed** (`161.35s`) | Includes 10 suites in `test_orchestration.py`: identical workload trace, `completed_observe_only`, `ThreadPoolExecutor` atomic concurrent triggers, lease-based active-cycle survival across `/overview` refreshes, real mid-cycle interruption + app restart recovery, identical resource-condition interference, request-level accounting (`submitted=completed+dropped+expired+failed`), oscillation/cooldown/rollback simulation, RBAC `401`/`403`, and >20% confounder detection, plus all Phases 1–10 regression & live Kind tests. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test -- --run; npm run build` | **28/28 Passed** (`9.97s`) + Build OK (`13.04s`) | Covers all 15 routes including `/experiments` & `/evaluation` (`OrchestrationPage.tsx`). |
| Level 5 (Runtime) | Live Cycle, 5-Scenario Benchmark & Browser Inspection | `http://localhost:5173/experiments` | **Passed** | Inspected updated `phase11-orchestration-top.png` and `phase11-orchestration-full.png`. |

---

## Phase 10 — Controlled Kubernetes Execution Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`) | `backend\.venv\Scripts\python.exe -m ruff check backend` | **Passed** (`All checks passed!`) | Clean across `execution/`, `models/execution.py`, `schemas/execution.py`, `routers/execution.py`, and `test_execution.py`. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 10 types, API client, hooks, and `ExecutionControlPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`0.96s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit, Security & Live Kind) | Full Backend + Live Kind + Phase 10 Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **46/46 Passed** (`147.35s`) | Includes RBAC/spoofing/unlisted/arbitrary-command negative tests (`401`/`403`/`422`), mocked K8s guardrail tests (unapproved/expired/tampered/failed-rollout/idempotency/rollback), live Kind `ecommerce/recommendation` scale `1->2` & rollback `2->1`, and all Phases 1–9 tests. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test -- --run; npm run build` | **27/27 Passed** (`11.45s`) + Build OK (`12.39s`) | Covers all 15 routes including `/execution` (`ExecutionControlPage.tsx`). |
| Level 5 (Runtime) | Live Kind Scale/Rollback & Browser Inspection | `run_p10_live.py` + `http://localhost:5173/execution` | **Passed** (`eplan-f9108d1c`, `erun-4c792180`, `erb-f033754b`) | Verified live Kind scale `1->2` (`2/2` ready, gen `8`), rollback `2->1` (`confirmed=True`), and inspected `phase10-execution-top.png` and `phase10-execution-full.png`. |

---

## Phase 9 — Request-Level Scheduling Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`) | `backend\.venv\Scripts\python.exe -m ruff check backend` | **Passed** (`All checks passed!`) | Clean across `scheduling/`, `models/scheduling.py`, `schemas/scheduling.py`, `routers/scheduling.py`, and `test_scheduling.py`. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 9 types, API client, hooks, and `RequestSchedulingPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`1.06s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit, Guardrail & Live Integration) | Full Backend + Live Kind + Phase 9 Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **41/41 Passed** (`140.25s`) | Includes 9 new Phase 9 tests (anti-spoofing, 5 policies, expired request drop, capacity/overload/retry caps, `ThreadPoolExecutor` concurrency & idempotency, parallel `payment \|\| shipping` DAG, Jain's fairness, and API end-to-end) plus all Phases 1–8 regression & live Kind tests. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test -- --run; npm run build` | **25/25 Passed** (`10.52s`) + Build OK (`13.87s`) | Covers all 14 routes including `/scheduling` (`RequestSchedulingPage.tsx`). |
| Level 5 (Runtime) | Live Kind Gateway, 5-Scenario Benchmark & Browser Inspection | `run_p9_bench.py` + `http://localhost:5173/scheduling` | **Passed** (`LIVE_CHK 1658.38ms`, `8 spans`, `LIVE_SPOOF blocked`, `5` scenarios x `5` policies) | Verified live 8-hop checkout & spoofed browse guardrails against Kind Gateway and inspected `phase9-scheduling-top.png` and `phase9-scheduling-full.png`. |

---

## Phase 8 — Agentic AI Supervisor Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`, `services/ecommerce`, `workloads`) | `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` | **Passed** (`All checks passed!`) | Clean across `agent/`, `models/agent.py`, `schemas/agent.py`, `routers/agent.py`, and `test_agent.py`. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 8 types, RBAC client headers, hooks, and `AgenticAiPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`1.06s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit, Security & Live Integration) | Full Backend + Live Kind + Security Guardrail Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **33/33 Passed** (`119.57s`) | Includes JWT HS256 RBAC verification (`401` on missing/tampered/expired/spoofed `X-Actor-Role`, `403` on `viewer`/`student`), hard `600ms` checkout SLA check (`649.83ms` blocked), migration delta terminology (`executed_k8s_migrations=0`), missing/stale telemetry (`None` never `0`), disallowed tool rejection, prompt-injection sanitization, malformed LLM fallback, and all Phases 1–7 live Kind tests. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test; npm run build` | **24/24 Passed** (`10.16s`) + Build OK (`12.02s`) | Covers all 14 routes including `/agentic-ai` (`AgenticAiPage.tsx` with Bearer JWT input & `0 K8s executed` label). |
| Level 5 (Runtime) | Live Kind Multi-Scenario Supervisor & Browser Inspection | `run_agent_exp.py` (5 scenarios + RBAC 403/200) + `http://127.0.0.1:5173/agentic-ai` | **Passed** (`11/11` guardrails passed across 5 scenarios; `RBAC 403/200`) | Inspected live `dec-fb1acb2e` / `rec-1a50ace7` (`awaiting_review`, `7` tool calls) in `phase8-agentic-top.png` and `phase8-agentic-full.png`. |

---

## Phase 7 — Mathematical Optimization Engine Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`, `services/ecommerce`, `workloads`) | `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` | **Passed** (`All checks passed!`) | Clean across `optimization/`, `models/optimization.py`, `schemas/optimization.py`, `routers/optimization.py`, and tests. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 7 types, API client, React Query hooks, and `OptimizationPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`1.14s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit & Live Integration) | Full Backend + Live Kind + Mathematical Validation Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **30/30 Passed** (`111.76s`) | Includes hand-verifiable small cluster test (control-plane exclusion, memory limit violation, parallel `payment \|\| shipping` DAG latency, asymmetric `s_ab` matrix, missing-cell non-zero tracking), infeasible scenario rejection (`checkout=450` RPS), deterministic seed reproducibility, non-dominance across Pareto candidates, and full Phase 1–6 Kind regression tests. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test; npm run build` | **23/23 Passed** (`10.27s`) + Build OK (`12.30s`) | Covers all 14 routes including `/optimization` (`OptimizationPage.tsx`). |
| Level 5 (Runtime) | Live 5-Scenario Multi-Seed Kind Experiments & Browser Inspection | `run_opt_exp.py` (`steady`, `flash_sale`, `noisy_neighbour`, `high_priority_burst`, `gradual_drift` x 3 seeds + `opt-55e23a8f` + `opt-e5e2fb97`) | **Passed** (`100%` feasible via `greedy`/`milp`/`nsga2`; `0%` on `current_k8s`; `opt-e5e2fb97` cleanly rejected infeasible) | Verified 40-point non-dominated Pareto scatter chart, worker node load (`7.7%–8.2%`), baseline table, and history in `phase7-optimization-top.png` and `phase7-optimization-full.png`. |

---

## Phase 6 — Load Forecasting Engine Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`, `services/ecommerce`, `workloads`) | `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` | **Passed** (`All checks passed!`) | Clean across all Phase 6 forecasting pipeline, models, routers, and tests. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified Phase 6 types, API client, React Query hooks, and `ForecastingPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`1.24s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit & Live Integration) | Full Backend + Live Kind + Prometheus + Forecasting Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **28/28 Passed** (`100.31s`) | Includes zero-MAPE & leakage-free chronological split tests, causal carry-forward & actual-monitoring forecast test (and GRU gate at `<120` pts), plus full 5-class flash-sale pipeline evaluation and live Kind/Prometheus/Locust/Interference regression checks. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test; npm run build` | **22/22 Passed** (`9.85s`) + Build OK (`12.27s`) | Covers all 14 routes including `/forecasting` (`ForecastingPage.tsx`). |
| Level 5 (Runtime) | Live Flash-Sale Evaluation & Headless Chrome Screenshots | `POST /api/v1/forecasting/run` (`flash_sale`, `150` pts, `seed=42`) + `http://127.0.0.1:5173/forecasting` | **Passed** (`5/5` classes completed) | `holt_winters` led 4 classes (`checkout` RMSE `0.4452`, MAE `0.3592`, MAPE `8.15%`); `moving_average` led `background` (`0.2062`). Captured and inspected `phase6-forecasting-top.png` and `phase6-forecasting-full.png`. |

---

## Phase 5 — Interference Measurement Engine Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`, `services/ecommerce`, `workloads`) | `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` | **Passed** (`All checks passed!`) | Clean across all Phase 5 interference modules, models, schemas, routers, and tests. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified Phase 5 types, hooks, API client, and `InterferencePage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`0.99s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit & Live Integration) | Backend + Live Kind + Prometheus + Interference Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **26/26 Passed** (`65.44s`) | Includes EWMA guardrail & asymmetric matrix tests, perf-resource curve fitting & unsuitability detection, resource-aware model & overview API tests, and `test_live_kind_controlled_profiling_all_stressors_and_competing_service` against live Kind cluster. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test; npm run build` | **21/21 Passed** (`10.10s`) + Build OK (`12.54s`) | Covers all 14 routes including `/interference` (`InterferencePage.tsx`). |
| Level 5 (Runtime) | Live Kind 14-Pair Profiling Sweep & Browser Inspection | `POST /api/v1/interference/experiments/start` (`exp-fb5941c5`: `checkout, browse, cart` vs `cpu_intensive, memory_intensive, io_intensive, network_intensive, browse`) | **Passed** (`14/24` matrix cells measured, `13.4%` max checkout slowdown, `1.0359` resource-model MAE/RMSE) | Verified `cart` 5-sample perf-resource curve honestly flagged `Unsuitable / Needs Data` (`R^2=0.0134 < 0.50`); inspected `phase5-interference-top.png` and `phase5-interference-full.png`. |

---

## Phase 4 — Monitoring and Observability Verification Results

| Level | Check / Suite | Command | Result | Scope & Notes |
|-------|---------------|---------|--------|---------------|
| Level 2 (Static) | Python lint (`backend`, `services/ecommerce`, `workloads`) | `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` | **Passed** (`All checks passed!`) | Clean across all monitoring, collector, API, and test modules. |
| Level 2 (Static) | Frontend TypeScript | `cd frontend; npm run typecheck` | **Passed** (`0` errors) | Verified all Phase 4 monitoring types and `MonitoringPage.tsx`. |
| Level 3 (Unit) | Microservice unit tests | `backend\.venv\Scripts\python.exe -m pytest tests -v` (in `services\ecommerce`) | **4/4 Passed** (`0.84s`) | Handler, simulated payment, stressor, and atomic stock checks. |
| Level 3 & 4 (Unit & Live Integration) | Backend + Live Kind + Prometheus + Locust Suite | `backend\.venv\Scripts\python.exe -m pytest backend -v` | **23/23 Passed** (`24.98s`) | Includes `safe_float` NaN/Inf unit tests, offline Prometheus `unavailable` check, mocked SQLite persistence & all 10 monitoring endpoints, and live `test_live_prometheus_targets_and_real_metrics_collection` verifying `31/31` targets UP, `4` nodes, `15` pods, and real PromQL metrics. |
| Level 3 & 4 (Frontend) | Frontend Vitest + Vite Production Build | `cd frontend; npm test; npm run build` | **20/20 Passed** + Build OK (`9.13s`) | Covers all 14 routes, Settings, Workloads, and Live Monitoring UI. |
| Level 5 (Runtime) | Live Prometheus + Locust + Headless Chrome Screenshots | `POST /api/v1/workloads/start` (`steady`, 6 users, 12s) + `POST /api/v1/monitoring/collect` | **Passed** (`31/31` UP, `0.2s` scrape age, `338` reqs, `54.08ms` mean, `176.92ms` P95, `0.0%` err) | Verified live telemetry across all 5 service chains and 16 service edges; captured & inspected `phase4-overview.png`, `phase4-monitoring-top.png`, `phase4-monitoring-full.png`. |
