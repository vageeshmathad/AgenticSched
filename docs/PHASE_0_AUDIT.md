# Phase 0 — Repository Audit, Compatibility Report & Development Roadmap

**Date:** 2026-12-14  
**Workspace:** `c:\Users\vagee\OneDrive\Desktop\CC project`

---

## 1. Repository Audit Findings

| Area | Current State | Details |
|------|---------------|---------|
| Repository Root | Empty | No existing source files, config files, README, or `.git` directory. |
| Frontend | Not present | No React/Vite/package files exist yet. |
| Backend | Not present | No FastAPI/Python application files exist yet. |
| Databases & APIs | Not present | No existing API schemas, migrations, or database engines in workspace. |
| Docker & Compose | Not present in repo | No `Dockerfile` or `docker-compose.yml` in repo. Docker Desktop `v29.6.1` + Compose `v5.3.0` installed on host. |
| Kubernetes Cluster | Inactive / Unreachable | `kind v0.33.0` and `kubectl v1.36.1` (Kustomize `v5.8.1`) are installed. `~/.kube/config` has context `kind-kind` (`127.0.0.1:50224`), but Docker Desktop (`com.docker.service`) and WSL2 (`docker-desktop`, `Ubuntu`) are currently **stopped**, so no cluster or worker nodes are currently reachable. |

---

## 2. Technology Compatibility Report

### Hardware & OS
- **OS:** Windows (with WSL2 enabled for Docker Desktop)
- **CPU:** 12 logical processors
- **Memory:** ~32 GB physical RAM (`34,121,031,680` bytes)
- **Assessment:** Sufficient headroom for a multi-node Kind cluster (1 control-plane + 3 worker nodes), Prometheus/cAdvisor/Node Exporter, lightweight e-commerce microservices, Locust, FastAPI, and Vite dev/build processes simultaneously.

### Toolchain & Runtime Matrix

| Component | Installed Version | Required / Planned | Compatibility Status |
|-----------|-------------------|--------------------|----------------------|
| Python | `3.14.4` (`pip 26.1.1`) | FastAPI, Pydantic, SQLAlchemy, pymoo, OR-Tools, Locust, Kubernetes client, statsmodels, Pytest | **Compatible (Isolated `.venv` required)** — Verified via `pip install --dry-run` that `pymoo-0.6.2`, `ortools-9.15.6755`, `locust-2.48.0`, `kubernetes-37.0.3`, `SQLAlchemy-2.1.10`, `statsmodels-0.15.0`, `pytest-9.2.0`, `ruff-0.17.7`, `gevent-26.9.0`, and `pydantic_core-2.50.5` (`cp314-win_amd64`) resolve cleanly. `ortools` upgrades `protobuf` (`5.29.6` -> `6.33.6`), so an isolated `backend/.venv` will protect global packages. |
| Node.js / npm | `v20.20.2` / `10.8.2` | React, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query, Recharts, Vitest | **Compatible** — Node 20 LTS meets Vite/React/Tailwind/Vitest requirements. |
| Docker / Compose | `29.6.1` / `v5.3.0` | Microservice image builds, local Kind nodes, local dev containers | **Installed, Stopped** — Docker Desktop must be started prior to Phase 2 cluster/container work. |
| Kind / kubectl | `v0.33.0` / `v1.36.1` | Multi-node local Kubernetes cluster & manifest management | **Installed** — Will provision a dedicated multi-node Kind config (`1` control-plane + `3` worker nodes) in Phase 2/10. |
| Helm / Minikube | Not installed | Optional | Not needed; `kind` + `kubectl` (`kustomize v5.8.1`) + Python `kubernetes` client cover all cluster operations. |
| LLM API Keys | None set in env | Agentic AI supervisor (Phase 8) | **Actionable Risk** — No `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, or `OLLAMA_HOST` set. Will implement configurable provider adapters + deterministic rule-based fallback so the loop runs and passes tests with or without external API keys. |

---

## 3. Missing Components & Technical Risks

1. **Missing Infrastructure & Codebase (Greenfield):** All 14 frontend views, FastAPI routers/services, e-commerce microservices, Locust workloads, monitoring stack, mathematical solvers, agentic loop, and K8s controller must be built from scratch across Phases 1–12.
2. **Docker Desktop & Kind Cluster Availability:** Currently stopped. Attempting K8s execution before Docker Desktop starts will fail; Phase 1 will keep K8s integration cleanly abstracted/optional (`cluster_status: unreachable` reported honestly, never faked) until Docker/Kind is started in Phase 2.
3. **Python 3.14 Edge Effects:** Although wheels resolved in `pip install --dry-run`, C-extension edge cases (e.g., `gevent` in Locust or `ortools`/`pymoo` runtime calls) must be tested inside `backend/.venv` during each phase's Level 3/5 verification.
4. **Windows Path & OneDrive Sync Overhead:** Workspace resides inside `OneDrive\Desktop\CC project`. Heavy folders (`node_modules`, `.venv`, Prometheus data, Docker volumes) can trigger OneDrive sync churn. Mitigation: keep `.gitignore` clean, avoid committing `.venv`/`node_modules`, and store Docker/Kind/Prometheus volume data outside the repo or in Docker named volumes.
5. **E-Commerce Microservices Resource Footprint (Phase 2 Preview):** Full upstream Google Online Boutique (Go/C#/Node/Java/Python mix) or Sock Shop can be heavy on local Kind clusters or use real/external components awkwardly. In Phase 2 we will formally evaluate Google Online Boutique, Sock Shop, and TeaStore vs. a lightweight, faithful open-source/custom-instrumented service-chain deployment so all 5 specified service chains (including parallel Payment[Sim] & Shipping and deferrable background workers) are cleanly testable on 3 Kind worker nodes.

---

## 4. Phase-Wise Development Roadmap

- **Phase 0 (Current):** Repository audit, compatibility check, architecture & tracking docs. *(Awaiting approval)*
- **Phase 1:** Enterprise React/TS/Vite/Tailwind/shadcn UI shell (all 14 routes) + modular FastAPI backend, health checks, SQLAlchemy foundation, Pytest + Vitest suite.
- **Phase 2:** Evaluate & deploy lightweight e-commerce microservices on multi-node Kind cluster with 5 service chains (Login, Browse, Cart, Checkout with parallel Payment[Sim]+Shipping, Background jobs) and end-to-end health/chain tests.
- **Phase 3:** Locust + synthetic workload generator (user flows + CPU/Mem/I/O/Net stressors; steady, flash-sale, burst, checkout-heavy, noisy-neighbour, gradual drift scenarios) + UI controls & execution logs.
- **Phase 4:** Prometheus, cAdvisor, Node Exporter integration + Python telemetry collector + live/historical APIs + dashboard charts distinguishing `unavailable` vs `0`.
- **Phase 5:** Pairwise interference measurement engine ($s_{ab}$, EWMA online updates), resource-performance profiling, validation report, matrix UI.
- **Phase 6:** Load forecasting engine (Moving Average, Holt-Winters, optional LSTM/GRU), RMSE/MAPE evaluation, actual-vs-predicted UI.
- **Phase 7:** Mathematical optimization engine (Greedy baseline, OR-Tools MILP, pymoo NSGA-II, Pareto front, constraint checks, weight selection, timing/objective tracking).
- **Phase 8:** Agentic AI supervisor (tool calling, state/forecast inspection, optimizer invocation, structured JSON decisions, strict guardrails, cooldown/migration budget/rollback, LLM + rule fallback, human approval mode UI).
- **Phase 9:** Request-level scheduling (6 classes, priority queues, deadline/slack scheduling, checkout protection, admission control, background deferral, overload tests).
- **Phase 10:** Kubernetes execution controller (affinity/placement, replica scaling, migration, PriorityClasses, cooldown, validation, rollback) & full closed-loop integration.
- **Phase 11:** Experimentation & evaluation suite (8 baseline/proposed schedulers x 5 scenarios, fixed seeds, confidence intervals, CSV/JSON export, strict pending-vs-completed honesty).
- **Phase 12:** End-to-end verification, security/performance checks, complete docs, final report & demo workflow.
