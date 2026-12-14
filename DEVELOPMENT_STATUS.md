# Development Status

**Project:** Agentic AI-Driven Adaptive Service Chain Scheduling for Multi-User E-Commerce Workloads  
**Current Phase:** Phase 3 — Workload Generation (Completed, Verified, Ready for Phase 4 Approval)  
**Last Updated:** 2026-12-14

---

## Phase Checklist

| Phase | Name | Status | Verification Gate |
|-------|------|--------|-------------------|
| Phase 0 | Repository Audit and Development Foundation | Completed | Approved |
| Phase 1 | Professional Frontend and Backend Foundation | Completed | Approved |
| Phase 2 | E-Commerce Microservices Environment | Completed | Approved |
| Phase 3 | Workload Generation | Completed | Levels 1–5 Verified |
| Phase 4 | Monitoring and Observability | Pending | Levels 1–5 |
| Phase 5 | Interference Measurement Engine | Pending | Levels 1–5 |
| Phase 6 | Load Forecasting Engine | Pending | Levels 1–5 |
| Phase 7 | Mathematical Optimization Engine | Pending | Levels 1–5 |
| Phase 8 | Agentic AI Supervisor | Pending | Levels 1–5 |
| Phase 9 | Request-Level Scheduling | Pending | Levels 1–5 |
| Phase 10 | Kubernetes Execution and Closed-Loop Integration | Pending | Levels 1–5 |
| Phase 11 | Experimentation and Research Evaluation | Pending | Levels 1–5 |
| Phase 12 | Final Polish and Validation | Pending | Levels 1–5 |

---

## Completed in Phase 3

- **Shared-State Consistency ([PHASE_3_STATE_CONSISTENCY.md](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/docs/PHASE_3_STATE_CONSISTENCY.md)):** Deployed `redis:7-alpine` (`infra/k8s/redis.yaml`) in namespace `ecommerce` and upgraded microservices to `agenticsched/ecommerce-svc:0.2.0` with `SharedStateStore` (`services/ecommerce/app/store.py`) supporting shared carts, atomic Lua stock reservation, Redis-backed order tracking (`GET /api/orders/{order_id}`, `GET /api/orders/user/{user_id}`), and bounded CPU/memory/I/O/network background stressors.
- **Locust Load Generator (`workloads/`):** Implemented `workloads/scenarios.py`, `workloads/locustfile.py`, and Linux container image `agenticsched/locust-runner:0.1.0` covering all 5 traffic scenarios (`steady`, `flash_sale`, `noisy_neighbour`, `high_priority_burst`, `gradual_drift`), reproducible random seeds, all 7 user/background request classes, safety caps (`<=50` users, `<=600s`), and live JSON snapshot export.
- **Control-Plane APIs & Persistence:** Added `WorkloadRunRecord` ([workload.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/models/workload.py)), typed schemas ([schemas/workload.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/schemas/workload.py)), orchestration service ([workload_service.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/services/workload_service.py)), and `/api/v1/workloads/*` endpoints ([routers/workloads.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/api/routers/workloads.py)).
- **Workload Management UI ([WorkloadsPage.tsx](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/frontend/src/pages/WorkloadsPage.tsx)):** Implemented scenario config, validation, start/stop controls, live polling telemetry cards, Recharts per-request-class latency chart, execution history table, and explicit `Synthetic` provenance labeling.

---

## Known Bugs & Environmental Limitations

- **Host-Side `gevent` Blocked by Windows Smart App Control:** Running Locust directly on the Windows host fails on `_gevent_clocal.pyd`; resolved cleanly by executing Locust inside `agenticsched/locust-runner:0.1.0` (`ADR-010`).
- **Docker Desktop Prerequisite:** Live Locust container execution and `kind-agenticsched` require Docker Desktop to be running.
- **In-Memory Fallback for Unit Tests:** `services/ecommerce/tests/test_handlers.py` sets `STATE_BACKEND=memory` for offline unit testing; live Kubernetes runs use Redis (`STATE_BACKEND=redis`).

---

## Next Tasks (Upon Phase 3 Approval -> Phase 4)

1. Deploy Prometheus, cAdvisor, and Node Exporter on `kind-agenticsched` (using reserved NodePort `30090` -> `127.0.0.1:9090`).
2. Add `/metrics` instrumentation to the 14 e-commerce microservices.
3. Build Python Prometheus metrics collector and live/historical monitoring APIs + Dashboard visualizations distinguishing `unavailable` vs `0`.
