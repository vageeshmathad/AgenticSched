# Phase 7 — Mathematical Problem Formulation
## Multi-Objective Service Placement and Replica Allocation for E-Commerce Service Chains

**Platform:** AgenticSched  
**Primary Solver:** `pymoo` NSGA-II (`IntegerRandomSampling`, `SBX`/`PM` with integer rounding + deterministic feasibility repair)  
**Reference Exact Solver:** `scipy.optimize.milp` (HiGHS MILP linearized reference; `ortools` native `.dll` hit Windows Smart App Control `WinError 4551`)  
**Baseline Comparators:** Current Kubernetes Placement + Resource-Aware Greedy Heuristic

---

## 1. Sets and Indices

- $\mathcal{S} = \{1, \dots, |\mathcal{S}|\}$: Set of e-commerce microservices (`gateway`, `authentication`, `user`, `catalog`, `search`, `recommendation`, `cart`, `inventory`, `pricing`, `payment`, `shipping`, `order`, `notification`, `background-workers`), optionally subsetted for focused test cases.
- $\mathcal{N}$: Set of Kubernetes nodes. $\mathcal{N}_{\text{avail}} = \{n \in \mathcal{N} \mid \text{ready}_n = \text{True} \land \text{schedulable}_n = \text{True}\}$ (excludes `control-plane` / unready nodes unless explicitly permitted).
- $\mathcal{C} = \{\text{login}, \text{browse}, \text{cart}, \text{checkout}, \text{background}\}$: Request classes / service chains.
- $k \in \{\text{cpu}, \text{memory}\}$: Hard infrastructure capacity dimensions.

---

## 2. Input Parameters and Provenance

Every parameter records explicit provenance (`actual`, `simulated`, `synthetic`, `blueprint`, `unavailable`):

- $C_n, M_n$: Allocatable CPU (cores) and Memory (MiB) capacity of node $n \in \mathcal{N}$ (from live Kubernetes node status or synthetic scenario config).
- $c_i^{\text{req}}, m_i^{\text{req}}$: Per-replica CPU request (cores) and Memory request (MiB) for service $i$ (parsed from `infra/k8s/ecommerce-services.yaml` or test spec).
- $c_i^{\text{unit}}, m_i^{\text{unit}}$: Demand-responsive per-replica CPU/memory footprint scaling with $\lambda_i / r_i$:
  $$c_i^{\text{load}}(r_i, \lambda_i) = c_i^{\text{req}} + \alpha_i^{\text{cpu}} \cdot \frac{\lambda_i}{r_i}$$
- $r_i^{\min}, r_i^{\max}$: Minimum and maximum allowed replica counts for service $i$.
- $\lambda_c$: Predicted arrival rate (RPS) for request class $c$ (integrated from Phase 6 Forecast Engine or explicit scenario profile), inducing service demand $\lambda_i = \sum_{c: i \in \text{chain}(c)} \lambda_c$.
- $\mu_i$: Single-replica request serving capacity (RPS) for service $i$ (fitted from Phase 5 Performance-Resource curve **only when validated as suitable**, otherwise configured operational service capacity baseline).
- $s_{a,b} \in \mathbb{R} \cup \{\text{None}\}$: Asymmetric pairwise interference factor between target service $a$ and co-located service/stressor $b$ (from Phase 5 EWMA/offline matrix; missing entries remain `None` and are **never** replaced with `0.0`).
- $\sigma_i^{\text{cpu}}, \sigma_i^{\text{mem}}$: Resource sensitivity weights for service $i$ from Phase 5.
- $y_{i,n}^{(0)} \in \mathbb{Z}_{\ge 0}$: Current replica placement prior to optimization.
- $\eta_{\text{headroom}} \in [0, 0.5)$: Safety headroom fraction (default `0.10`, i.e., max 90% utilization per node).

---

## 3. Decision Variables

- $y_{i,n} \in \mathbb{Z}_{\ge 0}$: Integer number of replicas of service $i \in \mathcal{S}$ placed on node $n \in \mathcal{N}$.
- $x_{i,n} \in \{0, 1\}$: Binary placement indicator derived via consistency link:
  $$x_{i,n} = \mathbb{I}(y_{i,n} \ge 1) \iff x_{i,n} \le y_{i,n} \le r_i^{\max} x_{i,n}$$
- $r_i = \sum_{n \in \mathcal{N}} y_{i,n} \in \mathbb{Z}_{\ge 0}$: Total replicas allocated to service $i$.

Replicas of a single service $i$ may be distributed across multiple worker nodes ($r_i > 1$ spread across $n \in \mathcal{N}_{\text{avail}}$).

---

## 4. Multi-Objective Functions (5 Distinct Objectives)

The optimization engine preserves and reports each objective separately on the Pareto front $\mathcal{P} \subset \mathbb{R}^5$:

### Objective 1: SLA & Service-Chain Latency ($J_{\text{SLA}}$)

For each service $i$, predicted processing delay under per-replica load $\rho_i = \frac{\lambda_i}{\mu_i r_i}$ and predicted interference factor $I_i \ge 0$ is modeled using a bounded M/M/1 queueing inflation factor:
$$d_i(y) = d_i^{\text{base}} \cdot \frac{1 + I_i(y)}{\max(0.05,\ 1 - \min(0.95,\ \rho_i))}$$
where $d_i^{\text{base}}$ incorporates Phase 5 P-R delay parameters $\phi^{\gamma_i}$ **only when** `model_suitable = True`, and defaults to observed baseline microservice hop latency otherwise.

Cross-node hop penalty $\delta_{\text{net}} \cdot \mathbb{I}(\text{endpoints}(u,v)\text{ share fewer nodes})$ adds intra-cluster bridge serialization overhead ($1.5\text{ ms}$ per remote hop).

For each service chain $c$, DAG execution respects **parallel branches** (`checkout` parallel group `checkout-settlement` containing `payment` and `shipping`):
$$L_{\text{checkout}}(y) = d_{\text{gw}} + d_{\text{cart}} + d_{\text{inv}} + d_{\text{pric}} + \max(d_{\text{pay}}, d_{\text{ship}}) + d_{\text{ord}} + d_{\text{noti}} + \Delta_{\text{net}}(y)$$
Priority-weighted SLA penalty (checkout $\pi_{\text{checkout}} = 3.0$, login/cart $= 1.5$, browse $= 1.0$):
$$J_{\text{SLA}}(y) = \sum_{c: \text{SLA}_c \neq \text{None}} \pi_c \left[ \max\left(0, \frac{L_c(y) - \text{SLA}_c}{\text{SLA}_c}\right) + 0.05 \frac{L_c(y)}{\text{SLA}_c} \right]$$

### Objective 2: Co-Location Interference ($J_{\text{intf}}$)

For each co-located ordered pair $(i, m)$ sharing node $n$ ($y_{i,n} \ge 1, y_{m,n} \ge 1, m \neq i$):
- If empirical asymmetric cell $s_{i,m}$ was measured in Phase 5 (`s_ab is not None`), use $s_{i,m}$ directly.
- Otherwise, use the Phase 5 resource-aware estimator $I_{i,m,n} = \sigma_i^{\text{cpu}} \frac{y_{m,n} c_m^{\text{load}}}{C_n} + \sigma_i^{\text{mem}} \frac{y_{m,n} m_m^{\text{req}}}{M_n}$ and count that pair as estimated rather than empirically measured (`interference_coverage_pct` and uncertainty note are always emitted; missing cells are **never** set to zero).
$$J_{\text{intf}}(y) = \sum_{i \in \mathcal{S}} \sum_{n \in \mathcal{N}} x_{i,n} \sum_{m \neq i : y_{m,n} > 0} w^{\text{crit}}_i \cdot \hat{I}_{i,m,n}$$

### Objective 3: Cluster Resource Imbalance ($J_{\text{bal}}$)

Let node utilization fractions be $U_n^{\text{cpu}} = \frac{1}{C_n}\sum_i y_{i,n} c_i^{\text{load}}$ and $U_n^{\text{mem}} = \frac{1}{M_n}\sum_i y_{i,n} m_i^{\text{req}}$ for $n \in \mathcal{N}_{\text{avail}}$:
$$J_{\text{bal}}(y) = \frac{1}{2} \left( \text{std}_{n \in \mathcal{N}_{\text{avail}}}(U_n^{\text{cpu}}) + \text{std}_{n \in \mathcal{N}_{\text{avail}}}(U_n^{\text{mem}}) \right)$$

### Objective 4: Infrastructure Resource Cost ($J_{\text{cost}}$)

$$J_{\text{cost}}(y) = \frac{1}{2} \left( \frac{\sum_{i,n} y_{i,n} c_i^{\text{req}}}{\sum_{n \in \mathcal{N}_{\text{avail}}} C_n} + \frac{\sum_{i,n} y_{i,n} m_i^{\text{req}}}{\sum_{n \in \mathcal{N}_{\text{avail}}} M_n} \right)$$

### Objective 5: Migration & Rescheduling Cost ($J_{\text{mig}}$)

$$J_{\text{mig}}(y) = \sum_{i \in \mathcal{S}} \sum_{n \in \mathcal{N}} p_i \left| y_{i,n} - y_{i,n}^{(0)} \right|$$
with higher disruption weight $p_i = 1.5$ for critical stateful/checkout services (`order`, `cart`, `inventory`, `payment`) and $p_i = 1.0$ otherwise.

---

## 5. Hard Feasibility Constraints (Never Silently Relaxed)

A solution $y$ is feasible iff **all** hard constraints hold simultaneously ($g_k(y) \le 0$):

1. **Node Availability ($g_{\text{avail}}$):** $y_{i,n} = 0\ \forall i \in \mathcal{S},\ \forall n \notin \mathcal{N}_{\text{avail}}$.
2. **Node CPU Headroom ($g_{\text{cpu}, n}$):** $\sum_{i \in \mathcal{S}} y_{i,n} c_i^{\text{load}}(r_i, \lambda_i) \le (1 - \eta_{\text{headroom}}) C_n \quad \forall n \in \mathcal{N}_{\text{avail}}$.
3. **Node Memory Headroom ($g_{\text{mem}, n}$):** $\sum_{i \in \mathcal{S}} y_{i,n} m_i^{\text{req}} \le (1 - \eta_{\text{headroom}}) M_n \quad \forall n \in \mathcal{N}_{\text{avail}}$.
4. **Replica Bounds & Placement Consistency ($g_{\text{rep}, i}$):** $r_i^{\min} \le r_i = \sum_{n \in \mathcal{N}_{\text{avail}}} y_{i,n} \le r_i^{\max} \quad \forall i \in \mathcal{S}$.
5. **Demand Capacity ($g_{\text{cap}, i}$):** $r_i \cdot \mu_i \ge 1.05 \cdot \lambda_i$ (prevents queue saturation $\rho_i \ge 0.952$) whenever $\lambda_i > 0$.
6. **Chain Dependency Integrity:** Every service in every active non-background chain must have $r_i \ge 1$.
7. **Migration Budget (when configured $M_{\max} < \infty$):** $\frac{1}{2}\sum_{i,n} |y_{i,n} - y_{i,n}^{(0)}| \le M_{\max}$ or total replica delta bounded when enforced.

If minimum feasible aggregate CPU/memory or replica capacity exceeds available cluster headroom ($r_i^{\min}$ or $\lceil 1.05\lambda_i / \mu_i \rceil$ cannot fit), the engine immediately diagnoses and returns **`feasible = False`** with exact per-node/per-service violation diagnostics.

---

## 6. Reference Linearized MILP Formulation (`scipy.optimize.milp` / HiGHS)

Because $J_{\text{SLA}}$ (M/M/1 denominator $1/(1-\rho)$), $J_{\text{intf}}$ (quadratic co-location products $x_{i,n} y_{m,n}$), and $J_{\text{bal}}$ (standard deviation) are **non-linear**, the exact MILP cannot solve all five non-linear objectives directly without approximation. Therefore:

1. **MILP Decision Variables:** integer $y_{i,n} \in [0, r_i^{\max}]$, binary $x_{i,n} \in \{0,1\}$, auxiliary deviation variables $d_{i,n}^+, d_{i,n}^- \ge 0$ for $|y_{i,n} - y_{i,n}^{(0)}| = d_{i,n}^+ + d_{i,n}^-$, and linearized load slack variables.
2. **MILP Exact Linear Constraints:** Enforces the **exact** Node CPU capacity, Node Memory capacity, Node availability, Replica bounds, and Demand capacity ($r_i \mu_i \ge 1.05 \lambda_i$) constraints matching NSGA-II.
3. **MILP Linearized Surrogate Objective:** Optimizes the exact linear weighted combination of normalized resource cost ($J_{\text{cost}}$), migration distance ($d_{i,n}^+ + d_{i,n}^-$), linearized static interference proxy, and criticality-weighted extra replica headroom, then evaluates the resulting MILP placement through the **exact same 5-objective evaluator** as NSGA-II for apples-to-apples comparison.
4. **Honest Limitation:** Single-objective linearized MILP yields one optimal corner solution under linear surrogates, whereas NSGA-II captures true non-linear queueing latency, pairwise interference products, standard-deviation load balance, and the full 5D Pareto trade-off frontier.

---

## 7. Known Assumptions & Limitations

- Queueing delay uses an analytical M/M/1-style single-stage congestion factor plus DAG max/sum aggregation rather than full distributed discrete-event packet simulation.
- Missing Phase 5 asymmetric interference entries stay unmeasured (`None`), falling back to resource-aware sensitivity estimates only with explicit uncertainty & coverage reporting.
- `ortools` C++ native DLL loading (`WinDLL`) is blocked by Windows Application Control policy (`WinError 4551`) in this environment, so exact MILP solves via `scipy.optimize.milp` (HiGHS).
