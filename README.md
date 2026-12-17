# AgenticSched
## Agentic AI-Driven Adaptive Service Chain Scheduling for Multi-User E-Commerce Workloads on Kubernetes

---

## 1. Project Overview

**AgenticSched** is a closed-loop, research-grade adaptive scheduling and observability platform for multi-user e-commerce microservice chains running on a multi-node Kubernetes (`Kind`) cluster. It integrates live cluster telemetry, empirical pairwise interference modeling, time-series workload forecasting, multi-objective placement optimization, request-level priority scheduling, a guardrail-enforced Agentic AI supervisor, and human-approved Kubernetes execution with audited rollback.

### Key Architectural Characteristics
* **Strict Data Provenance Separation:** Every API payload and UI metric carries an explicit provenance tag (`actual`, `simulated`, `synthetic`, `blueprint`, or `unavailable`). Offline or unmeasured metrics remain `None` (`Unavailable` in the UI) and are never fabricated as zeros.
* **5-Chain / 14-Service E-Commerce Topology:** Parameterized FastAPI microservices deployed across a 4-node Kind cluster (`1` control-plane + `3` worker nodes) with shared `redis:7-alpine` state (`atomic Lua` stock reservation) and Kubernetes `PriorityClass` isolation (`ecommerce-critical`, `ecommerce-normal`, `ecommerce-background-low`).
* **Empirical Interference + Forecasting + Multi-Objective Optimization:** Combines live pairwise contention profiling ($s_{ab}$) and EWMA updates with leakage-free chronological forecasting (`Moving Average`, `Holt-Winters`, data-gated `GRU`/`LSTM`) and 5-objective placement (`pymoo` `NSGA-II`, `scipy.optimize.milp` HiGHS, and `Greedy`).
* **Guardrailed, Proposal-Only Agentic AI Supervisor:** Enforces 11 whitelisted read/optimize tools, prompt-injection sanitization, strict JSON schema validation with deterministic fallback (`rule_fallback`), and 11 hard guardrails. The AI never mutates Kubernetes directly.
* **Human-Approved Kubernetes Execution & 15-Stage Orchestrator:** Translates approved recommendations into SHA-256 `plan_hash` execution plans enforced by 16 pre-execution checks, HS256 JWT RBAC (`operator`/`admin` only), narrowly scoped `agenticsched-executor` Kubernetes RBAC, rollout verification, and audited rollback.

---

## 2. System Architecture

### Architectural Diagram

```mermaid
graph TD
    User[Operator / Researcher / Locust] -->|Port 18000| UI[React Dashboard + FastAPI Control Plane]
    User -->|Port 18080| GW[Kind Gateway NodePort :30080]

    subgraph ControlPlane["FastAPI Control Plane (:18000)"]
        UI --> Mon[Monitoring Collector]
        UI --> Intf[Interference Engine]
        UI --> Fcst[Forecasting Engine]
        UI --> Opt[Optimization Engine: NSGA-II / MILP / Greedy]
        UI --> Agent[Agentic AI Supervisor: 11 Tools + 11 Guardrails]
        UI --> Sched[Request-Level Scheduler: 6 Classes / 5 Policies]
        UI --> Exec[Controlled K8s Executor: 16 Checks + Rollback]
        UI --> DB[(SQLite: agenticsched.db)]
    end

    subgraph KindCluster["4-Node Kind Cluster (kind-agenticsched)"]
        GW --> Auth[Authentication / User]
        GW --> Catalog[Catalog / Search / Recommendation]
        GW --> Cart[Cart / Inventory / Pricing]
        Cart --> Pay[Payment Simulated]
        Cart --> Ship[Shipping]
        Pay --> Order[Order / Notification]
        Ship --> Order
        GW --> BG[Background Workers]
        Cart -.-> Redis[(Redis 7-Alpine)]
        Prom[Prometheus :9090] -->|Scrapes 31 Targets| KindNodes[Node Exporter + cAdvisor + /metrics]
    end

    Mon -->|PromQL HTTP| Prom
    Exec -->|Scoped AppsV1Api + RBAC| KindCluster
```

### Services, Ports, and Infrastructure Topology

| Component | Deployment / Host | Port | Namespace / Persistence | Responsibility |
| :--- | :--- | :---: | :--- | :--- |
| **Control Plane & Dashboard** | FastAPI + React SPA (`uvicorn`) | `18000` | `agenticsched.db` (SQLite) | Unified REST API (`/api/v1/*`), SQLAlchemy audit trail, and 15-view UI |
| **Vite Dev Server (Optional)** | Node.js / Vite proxy | `5173` | Proxies `/api` -> `:18000` | Hot-reload frontend development server |
| **E-Commerce Gateway** | Kind NodePort (`30080`) | `18080` | `ecommerce` | Ingress router for 5 service chains & deadline propagation |
| **Core & Critical Services (13)** | Kind Deployments (`ecommerce-svc:0.3.0`) | `8000` (ClusterIP) | `ecommerce` + `redis:7-alpine` | `authentication`, `user`, `catalog`, `search`, `recommendation`, `cart`, `inventory`, `pricing`, `payment` (simulated), `shipping`, `order`, `notification`, `background-workers` |
| **Prometheus Server** | Kind NodePort (`30090`) | `9090` | `monitoring` (`emptyDir`) | Scrapes `31` targets across `prometheus`, `node-exporter`, `cadvisor`, and `ecommerce-services` |
| **Locust Runner** | Docker (`locust-runner:0.1.0`) | Ephemeral | `workloads/runs/` | Multi-scenario traffic & stressor generation outside host `gevent` constraints |

### Implemented E-Commerce Service Chains

| Chain | Priority Class | Target SLA | Topology |
| :--- | :--- | :---: | :--- |
| **Checkout** | `critical` (`ecommerce-critical`) | `600 ms` | `gateway -> cart -> inventory -> pricing -> (payment [simulated] \|\| shipping) -> order -> notification` |
| **Login** | `high` (`ecommerce-normal`) | `300 ms` | `gateway -> authentication -> user` |
| **Cart** | `high` (`ecommerce-normal`) | `350 ms` | `gateway -> authentication -> cart` |
| **Browse / Search** | `normal` (`ecommerce-normal`) | `400 ms` | `gateway -> catalog -> search -> recommendation` |
| **Background Ops** | `low` (`ecommerce-background-low`) | Best-effort | `gateway -> background-workers` (`cpu`, `memory`, `io`, `network` stressors) |

---

## 3. Control-Plane API Specification

Interactive OpenAPI documentation (Swagger UI) is served directly at **[http://127.0.0.1:18000/docs](http://127.0.0.1:18000/docs)**.

### API Endpoints Summary (`/api/v1`)

| Domain | Prefix / Route | Key Endpoints | Responsibility |
| :--- | :--- | :--- | :--- |
| **Health & System** | `/health`, `/system` | `GET /health`, `GET /health/ready`, `GET /system/status`, `GET /system/events` | Liveness/readiness, host `psutil` metrics, live probe status, and audit trail |
| **Cluster & Topology** | `/cluster`, `/services`, `/settings` | `GET /cluster/overview`, `POST /cluster/probe`, `GET /services/registry`, `GET/PUT /settings` | Live Kubernetes node/pod inventory, 14-service registry, and persisted thresholds |
| **Workloads** | `/workloads` | `GET /overview`, `GET /scenarios`, `POST /start`, `POST /{run_id}/stop` | Containerized Locust execution across 5 scenarios and 4 resource stressors |
| **Monitoring** | `/monitoring` | `GET /overview`, `POST /collect`, `GET /nodes`, `GET /pods`, `GET /chains`, `GET /targets` | Real PromQL queries, scrape freshness, and time-series history |
| **Interference** | `/interference` | `GET /overview`, `POST /experiments/start`, `POST /ewma/update`, `GET /resource-model` | Pairwise $s_{ab}$ sweeps, online EWMA matrix, and $R^2$-gated P-R curves |
| **Forecasting** | `/forecasting` | `GET /overview`, `POST /run`, `GET /series/{request_class}`, `GET /models/comparison` | Chronological `60/20/20` Moving Average, Holt-Winters, and GRU/LSTM runs |
| **Optimization** | `/optimization` | `GET /overview`, `POST /run`, `GET /runs/{id}/pareto`, `GET /runs/{id}/comparison` | Multi-objective placement across `nsga2`, `milp` (HiGHS), `greedy`, `current_k8s` |
| **Agentic AI** | `/agent` | `GET /overview`, `POST /decisions/run`, `POST /recommendations/{id}/approve\|reject` | 11-tool supervisor cycle, guardrail validation, and JWT RBAC proposal review |
| **Scheduling** | `/scheduling` | `GET /overview`, `PUT /policies`, `POST /requests/submit`, `POST /experiments/run` | Anti-spoof classification, bounded priority queue, DAG tracing, and 5-policy benchmarks |
| **Execution** | `/execution` | `POST /plans`, `POST /plans/{id}/approve`, `POST /plans/{id}/execute`, `POST /runs/{id}/rollback` | SHA-256 plan binding, 16-point validator, K8s Deployment scaling, and rollback |
| **Orchestration** | `/orchestration` | `GET /overview`, `PUT /policies`, `POST /cycles/run`, `POST /experiments/run`, `GET /experiments/export.csv` | 15-stage closed-loop orchestrator (`observe_only` default), stability guards, and CSV export |

---

## 4. Closed-Loop Supervisory & Guardrail Workflow

AgenticSched enforces strict separation between **AI/mathematical proposal generation** and **Kubernetes cluster mutation**. Every change to live replicas requires deterministic validation and explicit operator JWT authorization.

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Operator (JWT RBAC)
    participant Orch as 15-Stage Orchestrator
    participant Obs as Monitoring + Interference + Forecasting
    participant Opt as Optimization Engine (NSGA-II / MILP)
    participant Agent as Agentic AI Supervisor (11 Guardrails)
    participant Exec as Execution Engine (16 Checks)
    participant K8s as Kind Cluster (ecommerce)

    Operator->>Orch: POST /orchestration/cycles/run
    Orch->>Obs: Collect PromQL telemetry, s_ab matrix, class forecasts
    Obs-->>Orch: Typed observations (None for missing cells)
    Orch->>Agent: Run supervisory assessment (11 whitelisted tools)
    Agent->>Opt: Compute feasible Pareto placement (proposal_only=True)
    Opt-->>Agent: Candidate replica/node deltas
    Agent-->>Orch: Recommendation awaiting_review (0 K8s mutations)
    Operator->>Exec: POST /execution/plans + /approve (Bearer HS256 JWT)
    Exec->>Exec: Verify SHA-256 plan_hash + 16 safety & cooldown checks
    Operator->>Exec: POST /execution/plans/{id}/execute
    Exec->>K8s: AppsV1Api patch_namespaced_deployment_scale
    K8s-->>Exec: Confirm ready_replicas & observed_generation
```

### Guardrail & Consistency Guarantees
1. **Anti-Spoofing Request Classification:** Server-side `ROUTE_SPECS` ignore client `claimed_priority` / `X-Priority` headers and log `spoofing_detected=True` when a client attempts privilege escalation.
2. **Hard Constraint Preservation:** The optimizer never relaxes worker node CPU/memory headroom or replica bounds; infeasible burst scenarios return explicit diagnostics with `feasible=False`.
3. **Immutable Plan Integrity:** Execution plans hash `(recommendation_id, target_namespace, target_deployment, target_replicas)` with SHA-256 (`plan_hash`) and reject any tampered, expired, or unapproved plan.
4. **Lease-Based Cycle Recovery:** Long-running orchestration cycles refresh `lease_expires_at` (`120 s` lease) so UI polling never interrupts live cycles while crashed runs recover cleanly without replaying K8s actions.

---

## 5. Execution and Verification Guide

### Prerequisites
* **Docker Desktop** (with WSL2 backend enabled and sufficient memory/CPU headroom)
* **Kind** (`v0.33.0+`) and **kubectl** (`v1.36+`)
* **Python 3.11+** (tested with `3.14.3` inside `backend/.venv`)
* **Node.js 20+** and **npm** (tested with Node `v24.14.1` / npm `11.11.0`)

### Step 1: Build Images & Provision the Kind Cluster

```powershell
# 1. Build local e-commerce microservice and Locust runner images
docker build -t agenticsched/ecommerce-svc:0.3.0 services/ecommerce
docker build -t agenticsched/locust-runner:0.1.0 workloads

# 2. Create the 4-node Kind cluster (Gateway :18080, Prometheus :9090)
kind create cluster --config infra/kind/kind-cluster.yaml
kind load docker-image agenticsched/ecommerce-svc:0.3.0 --name agenticsched

# 3. Deploy Redis, 14 microservices, scoped RBAC, and Prometheus + exporters
kubectl --context kind-agenticsched apply `
  -f infra/k8s/namespace-and-priorities.yaml `
  -f infra/k8s/redis.yaml `
  -f infra/k8s/ecommerce-services.yaml `
  -f infra/k8s/execution-rbac.yaml `
  -f infra/monitoring/monitoring-rbac-and-exporters.yaml `
  -f infra/monitoring/prometheus.yaml
```

### Step 2: Install Dependencies & Start the Control Plane

```powershell
# Backend virtual environment (isolated from global packages)
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-lock.txt

# Frontend dependencies & production bundle (served by FastAPI)
npm --prefix frontend install
npm --prefix frontend run build

# Start FastAPI control plane + production dashboard
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 18000 --reload
```

### Step 3: Access the Live Interfaces
* **Platform Dashboard:** [http://127.0.0.1:18000](http://127.0.0.1:18000)
* **Swagger API Documentation:** [http://127.0.0.1:18000/docs](http://127.0.0.1:18000/docs)
* **Prometheus Metrics & Targets:** [http://127.0.0.1:9090](http://127.0.0.1:9090)
* **E-Commerce Gateway Health:** [http://127.0.0.1:18080/healthz](http://127.0.0.1:18080/healthz)

### Step 4: Run Full Automated Verification

```powershell
# Static lint across backend, microservices, and workloads
backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads

# Microservice unit tests (4/4)
Push-Location services\ecommerce; ..\..\backend\.venv\Scripts\python.exe -m pytest tests -v; Pop-Location

# Full backend + live Kind + Prometheus + Locust + Redis suite (56/56)
backend\.venv\Scripts\python.exe -m pytest backend -v

# Frontend TypeScript check, Vitest suite (30/30), and Vite build
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

---

## 6. Experimental Benchmarking and Evaluation

All experiments strictly tag output provenance (`actual` for live Kind/Prometheus measurements vs. `synthetic` for seeded discrete-event simulations).

### A. Live Kind Cluster & Observability Verification
* **Prometheus Scrape Coverage:** `31/31` targets UP (`prometheus`, `node-exporter` x4, `cadvisor-daemonset` x4, `kubernetes-cadvisor` x4, `kubernetes-nodes` x4, `ecommerce-services` x14).
* **Live Checkout Latency (`valid_seq_20`, `c=1`, `provenance="actual"`):** `100.0%` completion (`20/20`), mean `87.61 ms`, P95 `97.82 ms`, `0.0%` SLA violations (`<= 600 ms`). Under concurrency `c=4` (`valid_conc4_24`): `100.0%` completion (`24/24`), mean `112.13 ms`, P95 `256.99 ms`, `0.0%` SLA violations.
* **Controlled Pairwise Interference Sweep (`exp-fb5941c5`):** Measured `14/24` empirical cells against live Kind; memory/I/O contention caused up to `103.9%` slowdown on `cart` and `93.9%` on `browse` (vs. `13.4%` max on `checkout`), confirming why empirical $s_{ab}$ profiling outperforms static CPU/memory ratios (`MAE/RMSE = 1.0359`).
* **Controlled Kubernetes Execution (`eplan-f9108d1c` / `test_live_kind_controlled_scale_and_rollback`):** Verified SHA-256 plan creation, JWT approval, live `ecommerce/recommendation` scaling `1 -> 2` (`ready_replicas=2`), and audited rollback `2 -> 1`.

### B. Load Forecasting Comparison (`flash_sale`, 150 pts, `seed=42`, `60/20/20` chronological split)

| Request Class | Best Model | Moving Avg RMSE | Holt-Winters RMSE | GRU RMSE | LSTM RMSE |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `login` | `holt_winters` | `0.4393` | **`0.4249`** | `0.6464` | `0.8261` |
| `browse` | `holt_winters` | `1.7782` | **`1.4141`** | `3.5105` | `4.1856` |
| `cart` | `holt_winters` | `0.7304` | **`0.6174`** | `1.6814` | `1.9661` |
| `checkout` | `holt_winters` | `0.4611` | **`0.4452`** | `0.9654` | `1.1294` |
| `background` | `moving_average` | **`0.2062`** | `0.2436` | `0.2984` | `0.3734` |

### C. Multi-Objective Placement Comparison (`flash_sale`, `pop=36`, `gen=25`, `seeds=42..44`)

| Solver | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | Predicted Checkout Latency | SLA Viol % | Replicas | Migrations | Solver Runtime |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `current_k8s` | `0%` | `5.6659 ± 0.0000` | `737.2 ms` | `100.0%` | `14.0` | `0.0` | `1.7 ms` |
| `greedy` | `100%` | `0.1402 ± 0.0000` | `223.5 ms` | `0.0%` | `37.0` | `12.0` | `3.9 ms` |
| `milp` (HiGHS) | `100%` | `0.7676 ± 0.0000` | `478.2 ms` | `25.0%` | `27.0` | `7.0` | `178.6 ms` |
| `nsga2` (`pymoo`) | `100%` | **`0.1025 ± 0.0010`** | **`165.1 ms`** | **`0.0%`** | `63.3` | `29.0` | `3223.8 ms` |

### D. Request-Level Scheduling & Closed-Loop Orchestration (`synthetic`, `n=3` seeds)

* **5-Policy Request Scheduling (`high_priority_burst`, `200` reqs, `c=24`):** `strict_priority` improved checkout success over `fifo` (`93.4%` vs `86.6%`) at lower fairness (`0.6549`), while `weighted_fair_queuing` achieved `95.2%` checkout success with **`0.9331` Jain's Fairness Index** and `0` starvation incidents.
* **4-Strategy Closed-Loop Orchestration (`flash_sale`, `arrival_rps=56.0`, `n=3`):**
  * `optimization_no_agent` achieved the lowest completed P95 latency (`120.19 ± 61.46 ms`) and lowest contention interference (`0.1099`) via proactive `+1` scaling (`Action Churn Proxy = 0.952`).
  * `full_adaptive_orchestration` maintained `1.000` checkout success, `1.0000` Jain's fairness, and `0.0` expired requests (while `fixed_priority` expired `2.0` low-priority requests in `flash_sale`).

---

## 7. Implementation & Verification Matrix

| Subsystem | Key Modules | Verification Evidence |
| :--- | :--- | :--- |
| **Control Plane & Cluster Probe** | `backend/app/main.py`, `core/`, `services/cluster_service.py` | `test_api.py` (`7/7`), `test_services.py` (`2/2`), live probe `4` nodes / `15` pods |
| **E-Commerce Service Mesh** | `services/ecommerce/`, `infra/k8s/ecommerce-services.yaml`, `redis.yaml` | `test_handlers.py` (`4/4`), `test_phase2_chains.py` (all 5 chains live) |
| **Workload Generation** | `workloads/scenarios.py`, `locustfile.py`, `workload_service.py` | `test_workloads.py` (`4/4` incl. live Docker Locust & concurrent Redis checkouts) |
| **Prometheus Observability** | `backend/app/monitoring/`, `infra/monitoring/` | `test_monitoring.py` (`4/4`, `31/31` live targets UP, `None` on offline) |
| **Interference Measurement** | `backend/app/interference/` (`profiler.py`, `ewma.py`, `perf_resource.py`) | `test_interference.py` (`4/4` incl. live stressor & competing-service sweep) |
| **Load Forecasting** | `backend/app/forecasting/` (`data_prep.py`, `models.py`, `metrics.py`) | `test_forecasting.py` (`3/3`, zero-safe MAPE, leakage-free splits) |
| **Mathematical Optimization** | `backend/app/optimization/` (`context.py`, `evaluator.py`, `solvers.py`) | `test_optimization.py` (`3/3`, exact MILP, NSGA-II Pareto, infeasibility checks) |
| **Agentic AI Supervisor** | `backend/app/agent/` (`observer.py`, `tools.py`, `validator.py`, `llm_client.py`) | `test_agent.py` (`4/4`, 11-tool allowlist, prompt-injection defense, RBAC) |
| **Request-Level Scheduling** | `backend/app/scheduling/` (`classifier.py`, `policies.py`, `queue_manager.py`) | `test_scheduling.py` (`11/11`, anti-spoofing, parallel DAG, Jain's fairness) |
| **K8s Execution & Orchestrator** | `backend/app/execution/`, `backend/app/orchestration/` | `test_execution.py` (`3/3` incl. live scale/rollback), `test_orchestration.py` (`10/10`) |
| **Enterprise Dashboard UI** | `frontend/src/` (15 routes, `SubsystemReadiness.tsx`, Recharts) | `tsc --noEmit` (`0` errors), Vitest (`30/30`), `vite build` OK |

---

## 8. Repository Layout

```text
AgenticSched/
├── backend/
│   ├── app/
│   │   ├── api/routers/          # Modular FastAPI routers (/api/v1/*)
│   │   ├── core/                 # Settings, SQLAlchemy DB, HS256 JWT auth, logging, exceptions
│   │   ├── models/               # SQLAlchemy ORM persistence models
│   │   ├── schemas/              # Pydantic request/response & provenance contracts
│   │   ├── monitoring/           # PromQL client & cluster/pod/chain snapshot collector
│   │   ├── interference/         # Pairwise profiler, EWMA, resource model, P-R curve fitter
│   │   ├── forecasting/          # Chronological prep, Moving Avg, Holt-Winters, GRU/LSTM
│   │   ├── optimization/         # NSGA-II (pymoo), HiGHS MILP (scipy), Greedy, Pareto selector
│   │   ├── agent/                # Situation observer, 11 tools, 11 guardrails, LLM fallback
│   │   ├── scheduling/           # Route classifier, bounded RLock queue, 5 policies, DAG tracer
│   │   ├── execution/            # Scoped K8s client, 16-point validator, SHA-256 plan & rollback
│   │   ├── orchestration/        # 15-stage closed-loop orchestrator, leases, 4-strategy bench
│   │   └── services/             # Cluster probe, service catalog, workloads, system status
│   ├── tests/                    # 56 pytest unit, security, recovery & live Kind tests
│   └── requirements-lock.txt     # Exact pinned Python dependencies
├── frontend/
│   ├── src/
│   │   ├── api/                  # Typed fetch client & TanStack Query hooks
│   │   ├── components/           # AppShell, MetricCard, SubsystemReadiness, UI primitives
│   │   ├── pages/                # 15 route pages (Overview, Cluster, Monitoring, AI, Execution...)
│   │   └── __tests__/            # Vitest + React Testing Library suite (30 tests)
│   ├── package.json
│   └── vite.config.ts
├── services/ecommerce/           # Parameterized 14-role e-commerce microservice + Redis Lua store
├── workloads/                    # Locust scenarios & containerized runner image
├── infra/
│   ├── kind/kind-cluster.yaml    # 4-node Kind spec (Gateway :18080, Prometheus :9090)
│   ├── k8s/                      # Microservices, PriorityClasses, Redis, executor RBAC
│   └── monitoring/               # Prometheus, Node Exporter, cAdvisor manifests
├── docs/                         # Detailed phase engineering, security & experiment reports
├── documents/                    # Reference papers & project presentation deck
├── ARCHITECTURE.md               # Architecture diagrams, ADRs (ADR-001..ADR-019) & formulations
├── DEVELOPMENT_STATUS.md         # Phase checklist & limitations
├── PHASE_9_FINAL_AUDIT.md        # Request scheduling & distributed-consistency audit
├── TEST_REPORT.md                # Full verification record
└── README.md                     # Complete evaluator & deployment guide
```

---

## 9. Operational & Cluster Management Commands

```powershell
# Inspect Kind nodes, microservices, and monitoring pods
kubectl --context kind-agenticsched get nodes
kubectl --context kind-agenticsched -n ecommerce get deploy,pods -o wide
kubectl --context kind-agenticsched -n monitoring get pods

# Verify live endpoints
Invoke-RestMethod http://127.0.0.1:18000/api/v1/health
Invoke-RestMethod http://127.0.0.1:18080/healthz
Invoke-WebRequest http://127.0.0.1:9090/-/ready

# Tear down the Kind cluster when finished
kind delete cluster --name agenticsched
```

---

## Documentation Index

* [ARCHITECTURE.md](ARCHITECTURE.md) — Logical architecture, mathematical formulations, and Architecture Decision Records (`ADR-001` to `ADR-019`)
* [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — Phase implementation checklist and environmental notes
* [TEST_REPORT.md](TEST_REPORT.md) — Level 1–5 verification logs across all components
* [PHASE_9_FINAL_AUDIT.md](PHASE_9_FINAL_AUDIT.md) — Checkout SLA investigation, queue atomicity, and fairness audit
