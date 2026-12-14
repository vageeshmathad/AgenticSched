# AgenticSched — Agentic AI-Driven Adaptive Service Chain Scheduling

A research-grade adaptive scheduling platform for multi-user e-commerce microservice chains on Kubernetes, combining real-time observability, online interference modeling, workload forecasting, multi-objective optimization (MILP + NSGA-II), request-level priority scheduling, and a guardrail-enforced Agentic AI supervisor.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System architecture, service chains, optimization model, and ADRs
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — Current phase, completed milestones, and roadmap
- [TEST_REPORT.md](TEST_REPORT.md) — Genuine test and verification outcomes
- [docs/PHASE_0_AUDIT.md](docs/PHASE_0_AUDIT.md) — Phase 0 repository audit and compatibility report

## Quick Start (Phase 1 Foundation)

### Backend
```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```
OpenAPI documentation: `http://127.0.0.1:8000/docs`

### Frontend
```powershell
cd frontend
npm run dev
```
Dashboard URL: `http://localhost:5173`
