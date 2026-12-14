# Phase 7 — Experimental Results & Baseline Comparisons

**Execution Environment:** Live 4-node Kind Cluster (`agenticsched`, 1 control-plane + 3 schedulable worker nodes) via `/api/v1/optimization/run` (`source="auto"`, resolved to `data_provenance="actual"` topology + container requests from `infra/k8s/ecommerce-services.yaml`).  
**Note on Provenance:** Cluster node capacities, schedulability, and baseline replica placement are **actual** Kubernetes readings; scenario traffic profiles (`steady`, `flash_sale`, `noisy_neighbour`, `high_priority_burst`, `gradual_drift`) are **controlled scenario demand profiles**, and latencies/interference scores reported by the optimizer are **model predictions** (clearly separated from live measured latencies). Where empirical Phase 5 matrix cells were not populated in a fresh DB (`0/24` measured cells), interference used resource-aware estimates rather than zero, with `0%` empirical coverage flagged transparently.

---

## 1. Multi-Scenario Repeated-Seed Comparison (`pop=36`, `gen=25`, `seeds=42,43,44`)

### Scenario 1: `steady` (`opt-a544d40e`, `36` Pareto solutions)

| Method | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | $J_{\text{intf}}$ | $J_{\text{bal}}$ | $J_{\text{cost}}$ | $J_{\text{mig}}$ | Checkout Lat (ms) | SLA Viol % | Replicas | Migs | Runtime (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `current_k8s` | 0% | `0.3949 +/- 0.0000` | `0.3774` | `0.0098` | `0.0215` | `0.00` | `262.4` | `25.0%` | `14.0` | `0.0` | `2.0 +/- 0.0` |
| `greedy` | 100% | `0.0936 +/- 0.0000` | `0.5037` | `0.0021` | `0.0260` | `4.50` | `154.0` | `0.0%` | `18.0` | `2.0` | `2.4 +/- 0.0` |
| `milp` | 100% | `0.1255 +/- 0.0000` | `0.3974` | `0.0073` | `0.0228` | `1.50` | `153.1` | `0.0%` | `15.0` | `1.0` | `17.8 +/- 0.0` |
| `nsga2` | 100% | `0.0615 +/- 0.0002` | `1.7967` | `0.0109` | `0.0575` | `50.83` | `121.9` | `0.0%` | `47.3` | `20.7` | `2829.8 +/- 45.6` |

### Scenario 2: `flash_sale` (`opt-f71de162`, `36` Pareto solutions)

| Method | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | $J_{\text{intf}}$ | $J_{\text{bal}}$ | $J_{\text{cost}}$ | $J_{\text{mig}}$ | Checkout Lat (ms) | SLA Viol % | Replicas | Migs | Runtime (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `current_k8s` | 0% | `5.6659 +/- 0.0000` | `0.6786` | `0.0170` | `0.0368` | `0.00` | `737.2` | `100.0%` | `14.0` | `0.0` | `1.7 +/- 0.0` |
| `greedy` | 100% | `0.1402 +/- 0.0000` | `2.4307` | `0.0037` | `0.0623` | `27.50` | `223.5` | `0.0%` | `37.0` | `12.0` | `3.9 +/- 0.0` |
| `milp` | 100% | `0.7676 +/- 0.0000` | `1.0377` | `0.0007` | `0.0515` | `14.50` | `478.2` | `25.0%` | `27.0` | `7.0` | `178.6 +/- 0.0` |
| `nsga2` | 100% | `0.1025 +/- 0.0010` | `3.3752` | `0.0100` | `0.0895` | `72.00` | `165.1` | `0.0%` | `63.3` | `29.0` | `3223.8 +/- 71.5` |

### Scenario 3: `noisy_neighbour` (`opt-b132721f`, `36` Pareto solutions)

| Method | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | $J_{\text{intf}}$ | $J_{\text{bal}}$ | $J_{\text{cost}}$ | $J_{\text{mig}}$ | Checkout Lat (ms) | SLA Viol % | Replicas | Migs | Runtime (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `current_k8s` | 0% | `4.7330 +/- 0.0000` | `0.4745` | `0.0120` | `0.0265` | `0.00` | `512.9` | `75.0%` | `14.0` | `0.0` | `1.5 +/- 0.0` |
| `greedy` | 100% | `0.1054 +/- 0.0000` | `0.8460` | `0.0076` | `0.0345` | `8.00` | `194.1` | `0.0%` | `21.0` | `4.0` | `2.7 +/- 0.0` |
| `milp` | 100% | `0.1462 +/- 0.0000` | `0.6178` | `0.0007` | `0.0331` | `6.50` | `237.7` | `0.0%` | `20.0` | `3.0` | `82.7 +/- 0.0` |
| `nsga2` | 100% | `0.0695 +/- 0.0005` | `2.4840` | `0.0058` | `0.0725` | `61.67` | `133.0` | `0.0%` | `56.7` | `24.7` | `2951.3 +/- 17.9` |

### Scenario 4: `high_priority_burst` (`opt-5f1b2b49`, `36` Pareto solutions)

| Method | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | $J_{\text{intf}}$ | $J_{\text{bal}}$ | $J_{\text{cost}}$ | $J_{\text{mig}}$ | Checkout Lat (ms) | SLA Viol % | Replicas | Migs | Runtime (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `current_k8s` | 0% | `11.1402 +/- 0.0000` | `0.5689` | `0.0116` | `0.0321` | `0.00` | `1746.5` | `100.0%` | `14.0` | `0.0` | `1.3 +/- 0.0` |
| `greedy` | 100% | `0.1284 +/- 0.0000` | `1.8621` | `0.0015` | `0.0507` | `21.00` | `244.2` | `0.0%` | `31.0` | `9.0` | `3.8 +/- 0.0` |
| `milp` | 100% | `4.0624 +/- 0.0000` | `0.9806` | `0.0013` | `0.0431` | `11.00` | `1326.0` | `25.0%` | `24.0` | `5.0` | `134.2 +/- 0.0` |
| `nsga2` | 100% | `0.0866 +/- 0.0006` | `3.1027` | `0.0112` | `0.0842` | `71.83` | `163.3` | `0.0%` | `62.7` | `28.0` | `3031.7 +/- 58.8` |

### Scenario 5: `gradual_drift` (`opt-81668b1f`, `36` Pareto solutions)

| Method | Feasible Rate | $J_{\text{SLA}}$ (mean $\pm$ std) | $J_{\text{intf}}$ | $J_{\text{bal}}$ | $J_{\text{cost}}$ | $J_{\text{mig}}$ | Checkout Lat (ms) | SLA Viol % | Replicas | Migs | Runtime (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `current_k8s` | 0% | `4.7763 +/- 0.0000` | `0.5193` | `0.0132` | `0.0287` | `0.00` | `521.6` | `75.0%` | `14.0` | `0.0` | `1.9 +/- 0.0` |
| `greedy` | 100% | `0.1150 +/- 0.0000` | `1.0965` | `0.0041` | `0.0412` | `12.50` | `209.8` | `0.0%` | `25.0` | `6.0` | `3.5 +/- 0.0` |
| `milp` | 100% | `0.1527 +/- 0.0000` | `0.6879` | `0.0020` | `0.0367` | `8.00` | `218.2` | `0.0%` | `21.0` | `4.0` | `88.3 +/- 0.0` |
| `nsga2` | 100% | `0.0747 +/- 0.0008` | `2.9388` | `0.0070` | `0.0805` | `68.67` | `136.9` | `0.0%` | `62.3` | `27.0` | `3054.9 +/- 157.1` |

---

## 2. Pareto Compromise Inspection (`opt-55e23a8f`, `pop=40`, `gen=30`, `flash_sale`)

- **Pareto Front Count:** `40` strictly feasible non-dominated solutions.
- **Selected Compromise:** `J_SLA = 0.309`, `J_intf = 1.327`, `J_bal = 0.002`, `J_cost = 0.056`, `J_mig = 22.000`, `Checkout Latency = 421.53 ms`, `31` replicas (`+17` over current `14`), `10` migrations, worker CPU spread `7.7%` / `7.9%` / `8.2%`, `control-plane` untouched (`0.0%`).
- **Baseline Latency Extreme (`nsga2` lowest-latency corner):** `171.2 ms` checkout (`J_SLA=0.103`), at `J_intf=2.886`, `23.0` migrations.

## 3. Infeasibility Validation (`opt-e5e2fb97`, `checkout=500.0` RPS)

- Result: `feasible = False`, `status = "infeasible"`, `selected_recommendation = None`, explicit diagnostic reasons emitted (`gateway` needed `28` replicas > `max_replicas=6`, `cart` needed `39` > `4`, etc.). Hard constraints were never relaxed.

---

## 4. Analytical Takeaways

1. Default 1-replica Kubernetes deployment (`current_k8s`) saturates cleanly under burst demand (`0%` feasible across all 5 scenarios).
2. Exact HiGHS `milp` yields tight minimal replica sizing (`15–27` replicas) and low migration churn (`1–7`), but because its linear objective cannot directly capture non-linear M/M/1 latency curvature, it leaves `25%` SLA violation risk on `flash_sale` and `high_priority_burst`.
3. `pymoo` `nsga2` generates a genuine 36–40 point Pareto curve spanning latency-first corners (`121.9–165.1 ms`, `0%` SLA violations) to balanced low-migration compromises (`421.5 ms`, `J_bal=0.002`, `10` migrations), while `greedy` serves as a fast (`<5 ms`) heuristic baseline.
