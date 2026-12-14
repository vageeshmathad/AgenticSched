# Development Status

**Project:** Agentic AI-Driven Adaptive Service Chain Scheduling for Multi-User E-Commerce Workloads  
**Current Phase:** Phase 2 — E-Commerce Microservices Environment (Completed, Verified, Ready for Phase 3 Approval)  
**Last Updated:** 2026-12-14

---

## Phase Checklist

| Phase | Name | Status | Verification Gate |
|-------|------|--------|-------------------|
| Phase 0 | Repository Audit and Development Foundation | Completed | Approved |
| Phase 1 | Professional Frontend and Backend Foundation | Completed | Approved |
| Phase 2 | E-Commerce Microservices Environment | Completed | Levels 1–5 Verified |
| Phase 3 | Workload Generation | Pending | Levels 1–5 |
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

## Completed in Phase 2

- Verified Phase 1 UI design with actual browser screenshots (`Overview`, `Microservices`, `Live Monitoring`, `Agentic AI`, `Optimization Engine`).
- Evaluated Google Online Boutique, Sock Shop, and TeaStore in [docs/PHASE_2_EVALUATION.md](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/docs/PHASE_2_EVALUATION.md) and confirmed architecture with user.
- Provisioned dedicated 4-node Kind cluster `agenticsched` (`1` control-plane + `3` worker nodes) via [infra/kind/kind-cluster.yaml](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/infra/kind/kind-cluster.yaml), keeping pre-existing `kind` cluster untouched.
- Built and loaded `agenticsched/ecommerce-svc:0.1.0` ([services/ecommerce/](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/services/ecommerce/Dockerfile)) and deployed all 14 microservices + `PriorityClass` tiers (`ecommerce-critical`, `ecommerce-normal`, `ecommerce-background-low`) in namespace `ecommerce` ([infra/k8s/namespace-and-priorities.yaml](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/infra/k8s/namespace-and-priorities.yaml), [infra/k8s/ecommerce-services.yaml](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/infra/k8s/ecommerce-services.yaml)).
- Verified all 14 pods reached `1/1 Running` with `0` restarts and passed end-to-end tests across all 5 service chains (`Login`, `Browse`, `Cart`, `Checkout` with parallel `Payment[Sim] || Shipping`, and 4 `Background` operations) via Gateway NodePort `http://127.0.0.1:8080`.
- Connected [service_catalog.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/services/service_catalog.py) to live Kubernetes pod readiness (`14/14 deployed`, `provenance: actual`) and captured Phase 2 UI screenshots.

---

## Known Bugs & Environmental Limitations

- **Docker Desktop Session Dependency:** On this Windows host, Docker Desktop (`com.docker.backend.exe`) must remain running for `kind-agenticsched` (`127.0.0.1:8080`) and Kubernetes API probes to remain reachable.
- **In-Pod State Stores:** Phase 2 microservices keep lightweight in-pod dictionaries (`CARTS`, `INVENTORY_STOCK`, `ORDERS`, `BACKGROUND_JOBS`) per replica; shared external state / database backing can be added if multi-replica cart consistency is needed in later phases.
- **No Prometheus Scraping Yet:** `/metrics` instrumentation and Prometheus/cAdvisor/Node Exporter deployment are intentionally deferred to Phase 4.

---

## Next Tasks (Upon Phase 2 Approval -> Phase 3)

1. Build configurable Locust + synthetic workload generator (`workloads/` + FastAPI workload management service).
2. Support user-flow mixes (browse, search, login, cart, checkout, order tracking, background jobs) and resource stressors (CPU, memory, I/O, network).
3. Implement steady, flash-sale, burst, high-checkout, noisy-neighbour, and gradual-drift scenarios with UI controls and execution logs.
