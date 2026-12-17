# AgenticSched — Agentic AI-Driven Adaptive Service Chain Scheduling

An adaptive scheduling and observability control plane for multi-user e-commerce microservice chains on Kubernetes. AgenticSched integrates real-time Prometheus/cAdvisor telemetry, online pairwise interference profiling, time-series load forecasting, multi-objective placement optimization (`pymoo` NSGA-II, HiGHS MILP, Greedy), request-level priority scheduling, a guardrail-enforced Agentic AI supervisor, and human-approved Kubernetes execution with audited rollback.

---

## Core Capabilities

- **Kubernetes Cluster & Service Topology (`backend/app/services/`, `infra/`):** 14-microservice e-commerce suite deployed across a 4-node Kind cluster (`kind-agenticsched`) with Redis shared state and 5 prioritized service chains (`login`, `browse`, `cart`, `checkout` with parallel `payment || shipping`, and deferrable `background` workers).
- **Live Observability (`backend/app/monitoring/`):** Prometheus (`127.0.0.1:9090`), Node Exporter, cAdvisor, and microservice `/metrics` scraping with strict `actual` vs. `unavailable` provenance tracking (never zero-filling offline metrics).
- **Workload Generation (`workloads/`):** Containerized Locust traffic runner (`agenticsched/locust-runner:0.1.0`) supporting `steady`, `flash_sale`, `noisy_neighbour`, `high_priority_burst`, and `gradual_drift` scenarios with bounded CPU/memory/I/O/network stressors.
- **Interference Measurement Engine (`backend/app/interference/`):** Empirical pairwise slowdown profiling ($s_{ab}$), validated online EWMA updates, resource-aware contention estimation, and $R^2$-gated performance-resource curves.
- **Load Forecasting Engine (`backend/app/forecasting/`):** Chronological leakage-free `60/20/20` pipeline with Moving Average, Holt-Winters, and data-gated GRU/LSTM models.
- **Mathematical Optimization (`backend/app/optimization/`):** Multi-objective placement and replica sizing across 5 objectives ($J_{\text{SLA}}, J_{\text{intf}}, J_{\text{bal}}, J_{\text{cost}}, J_{\text{mig}}$) using `pymoo` NSGA-II, `scipy.optimize.milp` (HiGHS), and a resource-aware Greedy baseline (proposal-only).
- **Agentic AI Supervisor (`backend/app/agent/`):** Proposal-only supervisor with 11 whitelisted read/optimize tools, prompt-injection sanitization, 11 hard guardrails, optional LLM adapters with deterministic rule fallback, and JWT RBAC human review.
- **Request-Level Scheduling (`backend/app/scheduling/`):** Server-side 6-class routing with anti-spoofing, bounded queue management, 5 scheduling policies (`fifo`, `strict_priority`, `weighted_fair_queuing`, `earliest_deadline_first`, `adaptive_priority`), and parallel checkout DAG tracing.
- **Controlled Kubernetes Execution & Orchestrator (`backend/app/execution/`, `backend/app/orchestration/`):** Narrowly scoped Kubernetes RBAC (`agenticsched-executor`), SHA-256 plan integrity binding, 16-point pre-execution validation, Deployment scaling & rollout verification, audited rollback, and a 15-stage `observe_only`-default closed-loop orchestrator.
- **React + TypeScript Dashboard (`frontend/`):** 15-route dark-first enterprise interface built with Vite, Tailwind CSS, TanStack Query, and Recharts, served directly by FastAPI or via Vite dev proxy.

---

## Repository Structure

```text
AgenticSched/
├── backend/              # FastAPI control plane, domain engines, SQLAlchemy models, pytest suite
├── frontend/             # React + TypeScript + Vite dashboard & Vitest suite
├── services/ecommerce/   # 14-role parameterized FastAPI e-commerce microservice & unit tests
├── workloads/            # Locust scenarios & containerized runner
├── infra/                # Kind cluster config, K8s manifests, RBAC, Prometheus & exporters
├── docs/                 # Phase engineering, evaluation, RBAC, and audit reports
├── documents/            # Research reference papers & presentation deck
├── ARCHITECTURE.md       # System architecture, service chains, optimization model, ADRs
├── DEVELOPMENT_STATUS.md # Milestone checklist & operational notes
└── TEST_REPORT.md        # Verification & test outcomes
```

---

## Quick Start

### 1. Provision the Kind Cluster, Microservices & Monitoring (Optional for Local UI, Required for Live K8s Telemetry)

```powershell
# Build container images
docker build -t agenticsched/ecommerce-svc:0.3.0 services/ecommerce
docker build -t agenticsched/locust-runner:0.1.0 workloads

# Create 4-node Kind cluster (Gateway on 127.0.0.1:18080, Prometheus on 127.0.0.1:9090)
kind create cluster --config infra/kind/kind-cluster.yaml
kind load docker-image agenticsched/ecommerce-svc:0.3.0 --name agenticsched

# Deploy e-commerce suite, RBAC, and monitoring stack
kubectl --context kind-agenticsched apply -f infra/k8s/namespace-and-priorities.yaml -f infra/k8s/redis.yaml -f infra/k8s/ecommerce-services.yaml -f infra/k8s/execution-rbac.yaml -f infra/monitoring/monitoring-rbac-and-exporters.yaml -f infra/monitoring/prometheus.yaml
```

### 2. Backend Control Plane & Production Dashboard

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-lock.txt

cd frontend
npm install
npm run build
cd ..

backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 18000 --reload
```

- **Dashboard (Production UI):** `http://127.0.0.1:18000`
- **OpenAPI Documentation:** `http://127.0.0.1:18000/docs`
- **Prometheus UI:** `http://127.0.0.1:9090`
- **E-Commerce Gateway:** `http://127.0.0.1:18080`

### 3. Frontend Dev Server (Optional Hot Reload)

```powershell
cd frontend
npm run dev
```

Dev server runs at `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:18000`.

---

## Verification & Tests

```powershell
# Backend lint & tests
backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads
backend\.venv\Scripts\python.exe -m pytest backend -v

# Microservice unit tests
Push-Location services\ecommerce; ..\..\backend\.venv\Scripts\python.exe -m pytest tests -v; Pop-Location

# Frontend typecheck, unit tests & production build
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System architecture, service chains, optimization formulation, and ADRs
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — Milestone checklist and known limitations
- [TEST_REPORT.md](TEST_REPORT.md) — Verification results across all modules
- [PHASE_9_FINAL_AUDIT.md](PHASE_9_FINAL_AUDIT.md) — Request scheduling and distributed-consistency audit
