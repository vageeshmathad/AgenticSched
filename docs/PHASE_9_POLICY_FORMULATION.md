# Phase 9 — Scheduling Policy Formulation

## 1. Request Classes & Server-Assigned Priorities
| Route | Class | Chain ID | Priority | Target SLA (ms) | Queue |
|---|---|---|---|---|---|
| `/api/v1/checkout` | `checkout` | `checkout` | 100 | 600 | `q-critical` |
| `/api/v1/cart` | `cart` | `cart` | 75 | 300 | `q-high` |
| `/api/v1/login` | `login` | `login` | 70 | 250 | `q-high` |
| `/api/vagee` / `/api/v1/search` | `search` | `browse` | 45 | 400 | `q-normal` |
| `/api/v1/browse` | `browse` | `browse` | 40 | 400 | `q-normal` |
| `/api/v1/background` | `background` | `background` | 10 | 2500 | `q-background` |

*(Unknown routes safely fall back to `/api/v1/browse` with priority `40`.)*

## 2. Five Implemented Policies
1. **FIFO (`fifo`):** Minimizes `(arrived_ms, seq)`. Baseline with zero class differentiation.
2. **Strict Priority (`strict_priority`):** Minimizes `(-priority, arrived_ms, seq)`. Protects critical traffic but risks starving lower-priority classes under sustained bursts.
3. **Weighted Fair Queuing (`weighted_fair_queuing`):** Uses `WfqState` virtual finish time `start + 1 / weight_c` with default weights `{checkout: 10, cart: 6, login: 5, search: 4, browse: 4, background: 1}` to guarantee bounded progress for all classes.
4. **Earliest Deadline First (`earliest_deadline_first`):** Minimizes `deadline_ms`, discarding any request where `now_ms > deadline_ms`.
5. **Adaptive Priority (`adaptive_priority`):** Combines base priority, deadline slack urgency, anti-starvation aging (`aging_boost_per_sec` when wait approaches `starvation_threshold_ms`), queue pressure (`queue_fill_ratio`), and optional Phase 5-8 `SchedulerContextSignals` (`interference_penalty`, `forecast_pressure_ratio`, `recommended_checkout_boost`) without allowing an LLM to override deterministic guardrails.
