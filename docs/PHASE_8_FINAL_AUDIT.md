# Phase 8 — Final Security and Decision-Validity Audit

**Audit Date:** 2026-12-14  
**Scope:** Critical RBAC audit, Checkout SLA recommendation validity audit, Migration terminology audit, and Negative Guardrail Verification across completed Phase 8 (`backend/app/agent/`, `backend/app/api/routers/agent.py`, `backend/app/optimization/evaluator.py`, `frontend/src/pages/AgenticAiPage.tsx`).

---

## 1. Files Inspected

- `backend/app/api/routers/agent.py`
- `backend/app/agent/validator.py`
- `backend/app/agent/supervisor.py`
- `backend/app/services/settings_service.py`
- `backend/app/optimization/evaluator.py`
- `frontend/src/api/client.ts`
- `frontend/src/api/hooks.ts`
- `frontend/src/pages/AgenticAiPage.tsx`
- `backend/tests/test_agent.py`

---

## 2. Security Findings & Fixes (`X-Actor-Role` Header Spoofing)

### Finding
In the initial Phase 8 implementation, `POST /api/v1/agent/recommendations/{id}/approve` and `/reject` accepted `x_actor_role: Annotated[str, Header()] = "viewer"` and `x_actor_id` directly from the client HTTP headers. Because no server-side signature or session backed `X-Actor-Role`, **any client could obtain `operator` or `admin` approval privileges simply by sending `X-Actor-Role: operator`**.

### Fix Implemented
1. Created [auth.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/core/auth.py) implementing server-side **HS256 JWT** verification (`verify_actor_jwt` and FastAPI dependency `require_reviewer_actor`) using `Settings.auth_secret_key` ([config.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/core/config.py), initialized from `AUTH_SECRET_KEY` env var or ephemeral `secrets.token_urlsafe(32)` — never hardcoded).
2. Removed `X-Actor-Role` / `X-Actor-Id` header trust completely from [routers/agent.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/api/routers/agent.py). Both `/approve` and `/reject` now extract `actor.actor_id` and `actor.role` exclusively from the verified `Authorization: Bearer <token>` JWT.
3. Missing, malformed, tampered, or expired tokens are rejected with **HTTP `401 Unauthorized`**; authenticated tokens with `viewer`, `student`, or any non-`{"operator", "admin"}` role are rejected with **HTTP `403 Forbidden`** (even if a spoofed `X-Actor-Role: admin` header is also attached).
4. Updated [client.ts](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/frontend/src/api/client.ts) and [AgenticAiPage.tsx](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/frontend/src/pages/AgenticAiPage.tsx) to remove client-side role spoofing and accept an `Authorization: Bearer <JWT>` token input.

---

## 3. Recommendation Validity & Checkout SLA Findings

### Configured SLA
- `PlatformSettingsPayload.checkout_sla_ms` ([settings_service.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/services/settings_service.py)) and `SERVICE_CHAIN_BLUEPRINTS` (`checkout.target_sla_ms`) both configure **`600 ms`**.

### Five Live Scenario Decisions Audited (`PHASE_8_EXPERIMENT_RESULTS.md`)
All latency figures below are **predicted analytical queueing latencies** from Phase 7's `evaluate_placement`, distinct from live measured HTTP telemetry:

| Scenario | Decision ID | Predicted Checkout (ms) | Configured SLA (ms) | Pre-Audit Validation | Post-Audit Validation |
|---|---|---|---|---|---|
| `steady` | `dec-80bb7213` | `154.81 ms` | `600 ms` | Valid (`11/11`) | **Valid** (`<= 600 ms`) |
| `noisy_neighbour` | `dec-85068731` | `169.85 ms` | `600 ms` | Valid (`11/11`) | **Valid** (`<= 600 ms`) |
| `gradual_drift` | `dec-f26f0b4f` | `204.99 ms` | `600 ms` | Valid (`11/11`) | **Valid** (`<= 600 ms`) |
| `flash_sale` | `dec-80016ca2` | `390.32 ms` | `600 ms` | Valid (`11/11`) | **Valid** (`<= 600 ms`) |
| `high_priority_burst` | `dec-07c02d45` | **`649.83 ms`** | `600 ms` | **Incorrectly Passed (`11/11`)** | **Rejected (`sla_violation_check = False`)** |

### Why `649.83 ms` Happened & Fix Implemented
- In `high_priority_burst`, the Phase 7 Pareto compromise (`28` replicas, `13` reallocations) balanced cost and migrations against latency, yielding a **predicted** checkout latency of `649.83 ms` (`1` of `4` SLA-tracked chains violating = `25%` chain violation rate).
- In the pre-audit [validator.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/agent/validator.py), `sla_violation_check` only checked `rec.sla_violation_rate <= 0.5`, allowing a `25%` violation (`checkout = 649.83 ms > 600 ms`) to pass!
- **Fix:** `validate_candidate_recommendation` now enforces **both** `rec.sla_violation_rate <= 0.5` **and** `rec.checkout_latency_ms <= checkout_sla_ms` (`600 ms` from `PlatformSettingsPayload`). Any candidate exceeding `checkout_sla_ms` fails validation (`validation_passed=False`, `status="draft"`) and cannot be approved.

---

## 4. Migration Terminology Findings & Fix

### Finding
In [evaluator.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/optimization/evaluator.py), `total_migrations = math.ceil(sum(|y[i,j] - y0[i,j]|) / 2)` combines **net replica scale changes** (adding/removing pods) with **cross-node pod reassignments**, and the UI displayed it simply as `Migrations` — risking confusion with executed Kubernetes pod migrations.

### Fix Implemented
- [supervisor.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/agent/supervisor.py) `expected_delta` now explicitly reports:
  - `replica_scale_delta`: net replicas added/removed (`sum_i |r_i - r0_i|`)
  - `proposed_node_reassignments`: proposed cross-node moves
  - `executed_k8s_migrations`: `0` (Phase 8 is proposal-only; zero Kubernetes mutations occur)
- [AgenticAiPage.tsx](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/frontend/src/pages/AgenticAiPage.tsx) relabeled the KPI tile from `Migrations` to **`Proposed Reallocs`** with explicit **`0 K8s executed`** subtext.

---

## 5. Verification & Negative Guardrail Test Results

All positive and negative checks ran cleanly **after** all security, SLA, and UI fixes:

- **Ruff Lint:** `backend\.venv\Scripts\python.exe -m ruff check backend services\ecommerce workloads` -> **All checks passed!**
- **Backend + Live Kind + Security Tests (`pytest backend -v`):** **33/33 passed** (`119.57s`), including [test_agent.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/tests/test_agent.py) (`4/4` passed):
  - Missing `Authorization` -> **401**; spoofed `X-Actor-Role: operator` without JWT -> **401**; tampered JWT -> **401**; expired JWT -> **401**.
  - Valid `viewer` / `student` JWT with forged `X-Actor-Role: admin` header -> **403 Forbidden**.
  - Valid `operator` JWT -> **200 OK**, authenticated `sub`/`role` persisted in `AgentReviewRecord`.
  - `test_hard_checkout_sla_violation_blocks_validation`: `649.83 ms > 600 ms` fails `sla_violation_check` (`passed=False`).
  - Infeasible & expired recommendations blocked (`422`); synthetic provenance preserved; missing telemetry stays `None`/`unavailable`; disallowed tools rejected; LLM malformed output falls back safely.
- **Microservice Unit Tests (`services/ecommerce`):** **4/4 passed** (`0.90s`).
- **Frontend (`cd frontend; npm run typecheck; npm test; npm run build`):** TypeScript `0` errors, Vitest **24/24 passed** (`10.16s`), Vite production build succeeded (`12.02s`).

---

## 6. Remaining Limitations

- AgenticSched does not yet include a multi-user login endpoint or external IdP (OIDC/LDAP) user database; operator/admin HS256 JWTs must be issued server-side using `AUTH_SECRET_KEY`. Introducing a full identity provider is outside Phase 8 scope.
- `high_priority_burst` optimization parameters (`pop=24, gen=16` inside `run_decision_cycle`) may still propose compromises above `600 ms` unless solver weights/population favor lower latency; the hard SLA guardrail now safely blocks such candidates from passing validation.
