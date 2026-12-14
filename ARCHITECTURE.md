# System Architecture — Agentic AI-Driven Adaptive Service Chain Scheduling

**Status:** Phase 0 Baseline Architecture (Approved Pending User Review)  
**Last Updated:** 2026-12-14

---

## 1. Architectural Overview

The platform is a closed-loop, research-grade adaptive scheduling system for multi-user e-commerce microservice chains running on a multi-node Kubernetes cluster (Kind). It couples real-time observability (Prometheus, cAdvisor, Node Exporter), online pairwise interference modeling, workload forecasting, multi-objective mathematical optimization (MILP + NSGA-II + Greedy baseline), request-level priority scheduling, and a tool-using Agentic AI supervisor with strict validation guardrails.

Every metric, decision, and experimental output carries explicit provenance metadata (`actual`, `simulated`, or `synthetic`) so live cluster telemetry is never confused with simulated workloads or unrun experiments.

---

## 2. Logical Architecture Diagram

```
+-------------------------------------------------------------------------+
|                           OPERATOR / RESEARCHER                         |
+------------------------------------+------------------------------------+
                                     | HTTPS / Web UI
                                     v
+-------------------------------------------------------------------------+
|                 WEB DASHBOARD (React + TypeScript + Vite)               |
|  Tailwind CSS | shadcn/ui | TanStack Query | Recharts | React Router    |
|  14 Views: Overview, Cluster, Microservices, Chains, Workloads, Live    |
|  Monitoring, Interference, Forecasting, Optimization, Agentic AI,       |
|  Request Scheduling, Experiments, Evaluation & Reports, Settings        |
+------------------------------------+------------------------------------+
                                     | REST JSON API (/api/v1/*) + SSE/WS
                                     v
+-------------------------------------------------------------------------+
|                     FASTAPI BACKEND CONTROL PLANE                       |
|                                                                         |
|  +-----------------------+    +--------------------------------------+  |
|  | Monitoring Service    |    | Workload Management Service          |  |
|  | (PromQL + Metrics DB) |    | (Locust Runner + Scenario Engine)    |  |
|  +-----------+-----------+    +------------------+-------------------+  |
|              |                                   |                      |
|              v                                   v                      |
|  +-----------------------+    +--------------------------------------+  |
|  | Interference Engine   |    | Load Forecasting Engine              |  |
|  | (Pairwise s_ab + EWMA)|    | (MA, Holt-Winters, optional GRU/LSTM)|  |
|  +-----------+-----------+    +------------------+-------------------+  |
|              |                                   |                      |
|              +-----------------+-----------------+                      |
|                                |                                        |
|                                v                                        |
|  +-------------------------------------------------------------------+  |
|  |                 AGENTIC AI SUPERVISOR                             |  |
|  |  Tool-Calling Loop (Configurable LLM Provider + Rule Fallback)    |  |
|  |  Structured JSON Decisions -> Guardrails & Action Validator       |  |
|  +-------------------+---------------------------+-------------------+  |
|                      |                           |                      |
|                      v                           v                      |
|  +-----------------------------+   +---------------------------------+  |
|  | Mathematical Optimization   |   | Request Scheduling Engine       |  |
|  | Engine                      |   | (Priority Queues, Deadline/     |  |
|  | (Greedy, OR-Tools MILP,     |   |  Slack, Checkout Protection,    |  |
|  |  pymoo NSGA-II, Pareto)     |   |  Background Job Deferral)       |  |
|  +--------------+--------------+   +----------------+----------------+  |
|                 |                                   |                   |
|                 v                                   |                   |
|  +-----------------------------+                    |                   |
|  | Kubernetes Execution        |                    |                   |
|  | Controller (Client-Python)  |                    |                   |
|  | Cooldown, Affinity, Scale,  |                    |                   |
|  | Migrate, PriorityClass,     |                    |                   |
|  | Rollback                    |                    |                   |
|  +--------------+--------------+                    |                   |
|                 |                                   |                   |
|  +--------------+-----------------------------------+----------------+  |
|  | Experiment & Evaluation Engine (Seeds, Baselines, Stats, Exports) |  |
|  +-------------------------------------------------------------------+  |
|                 |                                                       |
|                 v                                                       |
|  +-------------------------------------------------------------------+  |
|  | Relational Persistence (SQLite/PostgreSQL via SQLAlchemy)         |  |
|  +-------------------------------------------------------------------+  |
+------------------------------------+------------------------------------+
                                     | Kubernetes API (kubernetes client)
                                     v
+-------------------------------------------------------------------------+
|               KUBERNETES CLUSTER (Kind: 1 CP + 3 Workers)               |
|                                                                         |
|  +-------------------------------------------------------------------+  |
|  | E-Commerce Microservices (Gateway, Auth, User, Catalog, Search,   |  |
|  | Recommendation, Cart, Inventory, Pricing, Payment[Sim], Shipping, |  |
|  | Order, Notification) + Deferrable Background Workers              |  |
|  +-------------------------------------------------------------------+  |
|  | Monitoring Stack: Prometheus + cAdvisor + Node Exporter           |  |
|  +-------------------------------------------------------------------+  |
+-------------------------------------------------------------------------+
        |                                                       ^
        | Scrape CPU, Mem, Net, Latency, Throughput, Errors     |
        +-------------------------------------------------------+
                     (Closed-Loop Telemetry Feedback)
```

---

## 3. E-Commerce Service Chains (Target Design for Phase 2)

1. **Login Chain:** `Gateway -> Authentication -> User`
2. **Browse Chain:** `Gateway -> Catalog -> Search -> Recommendation`
3. **Cart Chain:** `Gateway -> Authentication -> Cart`
4. **Checkout Chain (Highest Priority):**
   `Gateway -> Cart -> Inventory -> Pricing -> (Payment [Simulated] || Shipping) -> Order -> Notification`
5. **Background Operations (Deferrable / Lower PriorityClass):**
   `Recommendation Retraining`, `Reporting`, `Inventory Sync`, `Bulk Notifications`

---

## 4. Optimization & Control Loop Formulation

- **Interference Model (Phase 5):**
  - Pairwise slowdown: $s_{ab} = \frac{T_{ab} - T_a}{T_a}$
  - Online EWMA update: $\hat{s}_{ab}(t+1) = (1 - \lambda)\hat{s}_{ab}(t) + \lambda s^{\text{obs}}_{ab}(t)$
- **Multi-Objective Placement (Phase 7):**
  - Minimize $F = w_1 J_{\text{SLA}} + w_2 J_{\text{intf}} + w_3 J_{\text{bal}} + w_4 J_{\text{cost}} + w_5 J_{\text{mig}}$
  - Constraints: valid node assignment, CPU/memory/network capacity, resource headroom, service dependencies, chain latency SLA, and replica capacity.
- **Supervisory Loop (Phases 8 & 10):**
  `Monitor -> Analyze -> Forecast -> Decide -> Optimize -> Validate -> Execute -> Measure -> Repeat`
  - Guardrails: the agent never touches Kubernetes directly; all proposals pass constraint validation, cooldown limits, migration budgets, checkout capacity protection, max background deferral bounds, and rollback capability.

---

## 5. Planned Repository Folder Structure

```text
CC project/
├── ARCHITECTURE.md
├── DEVELOPMENT_STATUS.md
├── TEST_REPORT.md
├── README.md
├── .env.example
├── .gitignore
├── docs/
│   ├── PHASE_0_AUDIT.md
│   └── ... (phase reports, methodology, installation/execution guides)
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-lock.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── core/            # config, logging, exceptions, security, db
│   │   ├── api/routers/     # modular FastAPI routers per domain
│   │   ├── schemas/         # typed Pydantic request/response contracts
│   │   ├── models/          # SQLAlchemy ORM models
│   │   ├── services/        # domain orchestration services
│   │   ├── monitoring/      # Prometheus/cAdvisor/Node Exporter collectors
│   │   ├── interference/    # pairwise matrix & EWMA online profiling
│   │   ├── forecasting/     # Moving Average, Holt-Winters, optional GRU/LSTM
│   │   ├── optimization/    # Greedy, OR-Tools MILP, pymoo NSGA-II, Pareto
│   │   ├── agent/           # tool-calling supervisor, guardrails, fallback
│   │   ├── scheduler/       # priority queues, admission control, deferral
│   │   ├── k8s/             # Kubernetes python client controller & rollback
│   │   └── experiments/     # reproducible runner, baselines, stats, export
│   └── tests/               # unit & integration tests (pytest)
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── index.html
│   └── src/
│       ├── api/             # typed API client & TanStack Query hooks
│       ├── components/      # layout shell, UI primitives, charts, tables
│       ├── pages/           # 14 navigation views
│       ├── types/           # TypeScript domain contracts
│       └── __tests__/       # Vitest + React Testing Library tests
├── services/                # E-commerce microservices & Dockerfiles (Phase 2)
├── workloads/               # Locust & synthetic traffic profiles (Phase 3)
├── infra/
│   ├── kind/                # Multi-node Kind cluster specification
│   ├── k8s/                 # Microservices, PriorityClasses, RBAC manifests
│   ├── monitoring/          # Prometheus, cAdvisor, Node Exporter configs
│   └── docker-compose.yml   # Local dev support services
└── experiments/             # Experiment configs, seeds & exported reports
```

---

## 6. Architecture Decision Log

| ID | Decision | Rationale | Phase |
|----|----------|-----------|-------|
| ADR-001 | Use isolated Python `.venv` under `backend/.venv` | Prevents `protobuf` (`5.29.6` -> `6.33.6` required by `ortools`) and other dependency shifts from affecting global system Python 3.14 packages. | Phase 0 |
| ADR-002 | Use Kind (1 control-plane + 3 workers) with custom lightweight Python/FastAPI or Go/Node e-commerce microservices (evaluated in Phase 2) | Enables deterministic multi-node placement, interference testing, pod migration, and simulated payment without exceeding local machine RAM/CPU or deploying fragile external stacks blindly. | Phase 0 |
| ADR-003 | Configurable LLM provider + deterministic rule-based fallback for Agentic AI | No external LLM API keys are configured in the environment; dual-mode ensures reproducible academic experiments and zero-key testability alongside optional live LLM reasoning. | Phase 0 |
| ADR-004 | Explicit data provenance tagging (`actual`, `simulated`, `synthetic`, `blueprint`, `unavailable`) across API responses | Enforces non-negotiable rule against presenting simulated/demo metrics as live measurements. | Phase 0 |
| ADR-005 | Pin `sqlalchemy==2.0.59` and route Vite/Vitest Rollup through `@rollup/wasm-node` | Windows Smart App Control on this host blocks unsigned native extensions (`sqlalchemy 2.1.x` `_util_cy.pyd` and `rollup.win32-x64-msvc.node`); LTS SQLAlchemy 2.0 + WebAssembly Rollup run cleanly without disabling OS security controls. | Phase 1 |
| ADR-006 | Bound Kubernetes probe retries (`retries=0`, `0.5s` connect timeout) with 5s TTL cache | Prevents `/api/v1/system/status` from stalling >10s when Kind/Docker is offline, while `POST /api/v1/cluster/probe` forces a fresh probe and records an audit event. | Phase 1 |
| ADR-007 | Provision dedicated 4-node Kind cluster `agenticsched` (`kind-agenticsched`) separate from existing `kind` cluster | Preserves pre-existing user pods (`web-*`, `resource-demo-*`) in `kind` while providing 3 dedicated worker nodes (`127.0.0.1:8080` Gateway NodePort `30080`, `127.0.0.1:9090` reserved NodePort `30090`). | Phase 2 |
| ADR-008 | Deploy unified parameterized FastAPI microservice image (`agenticsched/ecommerce-svc:0.1.0`) across 14 Kubernetes Deployments | Delivers exact 14-service / 5-chain topology (~700 MB cluster footprint) with Kubernetes `PriorityClass` tiers (`ecommerce-critical`, `ecommerce-normal`, `ecommerce-background-low`) and parallel `Payment[Sim] || Shipping` checkout execution. | Phase 2 |
| ADR-009 | Deploy `redis:7-alpine` in `ecommerce` namespace for shared carts, atomic Lua inventory reservation, and order tracking | Eliminates per-pod replica drift (`CARTS`, `INVENTORY_STOCK`, `ORDERS`) under concurrent users, replica scaling, and pod migration with minimal (~30 MB) overhead. | Phase 3 |
| ADR-010 | Execute Locust (`locust==2.48.0`) inside `agenticsched/locust-runner:0.1.0` Linux container via FastAPI `WorkloadRunner` | Runs genuine `gevent`/Locust load shapes and HTTP clients cleanly while avoiding Windows Smart App Control blocks on `gevent`'s `_gevent_clocal.pyd` and keeping FastAPI's `asyncio` loop isolated. | Phase 3 |
| ADR-011 | Deploy Prometheus (`v2.55.1`), Node Exporter (`v1.8.2`), and cAdvisor (`v0.49.1`) in `monitoring` namespace alongside Kubelet `/metrics/cadvisor` | Combines host-level node telemetry (`node-exporter`) and pod container metrics (`kubernetes-cadvisor`) with low-cardinality application `/metrics` (`prometheus-client`) while setting `automountServiceAccountToken: false` on cAdvisor to avoid host `/var/run` mount conflicts. | Phase 4 |
| ADR-012 | Connect FastAPI `PrometheusClient` over pooled `127.0.0.1:9090` with explicit `None` for `NaN`/offline metrics | Avoids Windows IPv6 `localhost` loopback connect delays (~2s per request) and strictly prevents conflating unavailable/insufficient-window metrics with `0.0`. | Phase 4 |
| ADR-013 | Asymmetric empirical slowdown matrix (`s_ab`) + validated EWMA + suitability-gated performance-resource curve fitting (`scipy` least-squares) | Resting pod CPU/memory ratios (`I_i`) under-predict HTTP queueing contention during bursts; empirical pairwise profiling, outlier-guarded EWMA, and $R^2$-gated sizing prevent unsafe placement/capacity assumptions. | Phase 5 |
| ADR-014 | Leakage-free chronological splitting (`60/20/20`), causal last-value resampling, zero-guarded MAPE, and data-gated (`>=120` samples) NumPy GRU/LSTM alongside Moving Average & Holt-Winters | Prevents train/test leakage and `inf` MAPE errors during zero-RPS intervals, avoids PyTorch weight/dependency bloat while keeping genuine reproducible sequence evaluation only where sufficient samples justify it. | Phase 6 |
| ADR-015 | Multi-objective placement & replica optimization using `pymoo` NSGA-II + `scipy.optimize.milp` (HiGHS) reference + Greedy heuristic on an integer replica-node matrix $Y_{S \times N}$ with parallel DAG chain latency and explicit `None` handling for missing Phase 5 cells | `ortools` native `WinDLL` is blocked by Windows Application Control policy (`WinError 4551`); `pymoo` captures non-linear M/M/1 queueing, DAG parallel branches (`payment \|\| shipping`), asymmetric interference, and true 5D Pareto trade-offs while HiGHS provides exact linear feasibility verification. | Phase 7 |
| ADR-016 | Proposal-only Agentic AI Supervisor (`backend/app/agent/`) with 11 whitelisted read/optimize tools, deterministic situation/evidence classifiers, 11-point hard guardrail validator, strict `LlmStructuredOutput` + deterministic fallback, and RBAC-gated (`X-Actor-Role`) human review | Prevents unvalidated LLM hallucinations, prompt injection, or autonomous Kubernetes mutations from reaching cluster state while keeping all decisions explainable and auditable. | Phase 8 |
| ADR-017 | Request-Level Scheduling Engine (`backend/app/scheduling/`) with server-side route classification (`ROUTE_SPECS`), bounded `RLock`/Redis-mirrored queue, 5 deterministic policies (`fifo`, `strict_priority`, `weighted_fair_queuing`, `earliest_deadline_first`, `adaptive_priority`), parallel `payment \|\| shipping` DAG tracing, and Jain's Fairness benchmarking | Protects checkout under contention and blocks client priority spoofing (`spoofing_detected`) without autonomous Kubernetes scaling or pod mutations (deferred to Phase 10). | Phase 9 |
| ADR-018 | Controlled Kubernetes Execution Engine (`backend/app/execution/`, `infra/k8s/execution-rbac.yaml`) with SHA-256 plan integrity hashing, 16-point pre-execution validation, HS256 JWT RBAC approval, allowlisted `AppsV1Api` scale/rollout verification, and audited rollback | Translates approved Phase 8 recommendations into live Kind Deployment scaling while blocking unapproved, stale, tampered, or unauthorized operations and keeping `redis` and cluster-admin resources immutable. | Phase 10 |
| ADR-019 | 15-Stage Adaptive Scheduling Orchestrator (`backend/app/orchestration/`) defaulting to `observe_only`, enforcing cooldown/hysteresis/hourly action budgets, crash recovery (`interrupted`), >20% workload confounder detection, and 4-strategy x 5-scenario statistical evaluation | Integrates Phases 4–10 into a single auditable closed loop while preserving Phase 10 human approval for all Kubernetes mutations and preventing control-loop oscillation. | Phase 11 |
