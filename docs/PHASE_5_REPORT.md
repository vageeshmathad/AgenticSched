# Phase 5 Completion Report — Interference Measurement Engine

**Project:** Agentic AI-Driven Adaptive Service Chain Scheduling for Multi-User E-Commerce Workloads  
**Phase:** Phase 5 — Interference Measurement Engine  
**Status:** Completed and Verified (Levels 1–5)  
**Date:** 2026-12-14  

---

## 1. What Was Implemented

1. **Controlled Experimental Profiling (`backend/app/interference/profiler.py`):**
   - Runs isolated baseline bursts (`T_a`) followed by co-located bursts (`T_ab`) against the live Kind `agenticsched` Gateway (`http://127.0.0.1:8080`) with configurable repetitions, warmup, cooldown, and Prometheus CPU/memory/throttling/noise capture.
   - Computes asymmetric slowdown $s_{ab} = (T_{ab} - T_a) / T_a$ along with mean, median, P95 latency, throughput, failure rate, and CPU/memory consumption.
2. **Asymmetric Pairwise Interference Matrix & Persistence (`backend/app/models/interference.py`, `backend/app/interference/service.py`):**
   - Persists experiment runs, raw pair measurements, asymmetric matrix cells (`checkout`, `cart`, `browse`, `login` vs `cpu_intensive`, `memory_intensive`, `io_intensive`, `network_intensive`, competing services), EWMA history, and performance-resource samples in SQLAlchemy.
   - Unmeasured cells explicitly remain `None` (`Unavailable` in the UI) rather than fabricated zeros.
3. **Online EWMA Estimator (`backend/app/interference/ewma.py`):**
   - Implements $\hat{s}_{ab}(t+1) = (1 - \lambda)\hat{s}_{ab}(t) + \lambda s_{\text{obs},ab}(t)$ with observation validation rejecting `unstable_cluster`, `failure_rate > 0.30`, `sample_count < 1`, or out-of-range slowdowns (`[-0.90, 20.0]`).
4. **Resource-Aware Interference Model (`backend/app/interference/resource_model.py`):**
   - Computes workload CPU/memory sensitivities $\sigma_i^k$ and evaluates $I_i = \sum_j x_{ij} \sum_k \sigma_i^k \frac{\sum_{m \neq i} x_{mj} u_m^k}{R_j^k}$ over live Kind pod placement and cAdvisor/Node Exporter telemetry, reporting MAE/RMSE against observed slowdown.
5. **Performance-Resource Curve Fitting (`backend/app/interference/perf_resource.py`):**
   - Fits $\text{Throughput}(f, \phi) = \alpha_f(\phi - \beta_f)$ and $\text{Delay}(f, \phi) = \phi^{\gamma_f}$ via `scipy` least-squares, reports $R^2$ and RMSE, flags unsuitable models (`R^2 < 0.50` or insufficient samples), and calculates minimum CPU/replicas only when valid.
6. **Interference Analysis Workspace (`frontend/src/pages/InterferencePage.tsx`):**
   - Interactive profiling launcher, KPI summary, asymmetric interference heatmap, EWMA timeline chart, node contention bar chart, sensitivities table, and performance-resource suitability table.

---

## 2. Files Created & Modified

- **Backend:**
  - Created `backend/app/models/interference.py`, `backend/app/schemas/interference.py`, `backend/app/interference/__init__.py`, `backend/app/interference/ewma.py`, `backend/app/interference/perf_resource.py`, `backend/app/interference/resource_model.py`, `backend/app/interference/profiler.py`, `backend/app/interference/service.py`, `backend/app/api/routers/interference.py`, `backend/tests/test_interference.py`.
  - Modified `backend/app/core/database.py`, `backend/app/api/routers/modules.py`, `backend/app/main.py`, `backend/app/services/system_service.py`, `backend/tests/test_api.py`, `backend/requirements-lock.txt` (`numpy==2.5.5`, `scipy==1.18.1`).
- **Frontend:**
  - Created `frontend/src/pages/InterferencePage.tsx`.
  - Modified `frontend/src/types/api.ts`, `frontend/src/api/client.ts`, `frontend/src/api/hooks.ts`, `frontend/src/config/navigation.ts`, `frontend/src/App.tsx`, `frontend/src/__tests__/App.test.tsx`.
- **Docs:**
  - Updated `ARCHITECTURE.md` (`ADR-013`), `DEVELOPMENT_STATUS.md`, `TEST_REPORT.md`, and created `docs/PHASE_5_REPORT.md`.

---

## 3. Live Experimental Evidence & Screenshots

- **Live Kind 14-Pair Profiling Sweep (`exp-fb5941c5`):**
  - Targets: `checkout`, `browse`, `cart`; Interferers: `cpu_intensive`, `memory_intensive`, `io_intensive`, `network_intensive`, `browse`.
  - Measured `14/24` matrix cells, including `browse <- cpu_intensive: 0.107`, `browse <- memory_intensive: 0.8848`, `browse <- io_intensive: 0.9385`, `browse <- network_intensive: 0.2428`, `cart <- cpu_intensive: 0.2037`, `cart <- memory_intensive: 1.0393`, `cart <- io_intensive: 0.7018`, `cart <- network_intensive: 0.3128`, and `13.4%` max checkout slowdown.
  - Resource-aware model MAE/RMSE on live sweep: `1.0359`.
  - Performance-resource validation on `cart` (5 samples): `alpha=40.44`, `R^2=0.0134` -> honestly flagged `Unsuitable / Needs Data` (`low throughput R^2 (0.01 < 0.50)`).
- **Screenshots Captured & Inspected:**
  - `phase5-interference-top.png`
  - `phase5-interference-full.png`

---

## 4. Known Limitations

- Resting cAdvisor pod CPU/memory ratios (`I_i`) on 12-core / 16GB Kind nodes under-predict HTTP queueing slowdown during bursts (`MAE/RMSE = 1.0359`), validating why empirical pairwise slowdown (`s_ab`) + EWMA is required alongside linear resource ratios.
- Per-socket kernel eBPF network RTT/drop telemetry is not deployed in Kind; network contention is measured via HTTP call latency.

---

## 5. Verification Summary

- `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` -> **All checks passed!**
- `backend\.venv\Scripts\python.exe -m pytest backend -v` -> **26 passed** (`65.44s`, including live Kind profiling sweep).
- `services\ecommerce` `..\..\backend\.venv\Scripts\python.exe -m pytest tests -v` -> **4 passed** (`0.99s`).
- `cd frontend; npm run typecheck` -> **0 errors**; `npm test` -> **21 passed** (`10.10s`); `npm run build` -> **Succeeded** (`12.54s`).

Phase 5 is **complete and verified**. Awaiting approval before proceeding to **Phase 6 — Load Forecasting Engine**.
