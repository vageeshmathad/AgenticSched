# Phase 4 Completion Report — Monitoring and Observability

**Date:** 2026-12-14  
**Phase Status:** Verified & Ready for Phase 5 Approval

---

## 1. Monitoring Infrastructure Deployed
- **Namespace `monitoring`:** [monitoring-rbac-and-exporters.yaml](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/infra/monitoring/monitoring-rbac-and-exporters.yaml) and [prometheus.yaml](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/infra/monitoring/prometheus.yaml).
- **Components Running on `kind-agenticsched`:**
  - `prometheus` (`prom/prometheus:v2.55.1`, NodePort `30090` -> `http://127.0.0.1:9090`): `1/1 Running`
  - `node-exporter` (`prom/node-exporter:v1.8.2` DaemonSet): `4/4 Running` across control-plane + 3 workers
  - `cadvisor` (`gcr.io/cadvisor/cadvisor:v0.49.1` DaemonSet): `4/4 Running` across all 4 nodes (`automountServiceAccountToken: false`, `--containerd=/run/containerd/containerd.sock`)
  - **Application `/metrics` (`agenticsched/ecommerce-svc:0.3.0`):** All 14 microservices instrumented with low-cardinality counters, histograms, and gauges ([metrics.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/services/ecommerce/app/metrics.py)).
- **Scrape Targets Verified (`31/31 UP`, `0 DOWN`):**
  - `prometheus` (`1/1`), `node-exporter` (`4/4`), `cadvisor-daemonset` (`4/4`), `kubernetes-cadvisor` (`4/4`), `kubernetes-nodes` (`4/4`), `ecommerce-services` (`14/14`).

## 2. Backend Collector & APIs
- Implemented [prometheus_client.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/monitoring/prometheus_client.py), [collector.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/monitoring/collector.py), [service.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/monitoring/service.py), [models/monitoring.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/models/monitoring.py), [schemas/monitoring.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/schemas/monitoring.py), and [routers/monitoring.py](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/backend/app/api/routers/monitoring.py).
- **Observed Live Sample (`POST /api/v1/monitoring/collect?window=5m`):**
  - Freshness: `31/31 UP`, scrape age `0.2s`
  - Cluster Infra (Node Exporter): `15.51%` CPU, `30.93%` Memory across 4 nodes
  - Gateway App Metrics: `338` requests, `1.02` RPS, `54.08 ms` mean latency, `176.92 ms` P95 latency, `0.00%` error rate
  - Service Chains (`login` mean `46.25ms`/P95 `170.0ms`; `browse` `47.01ms`/`84.61ms`; `cart` `44.33ms`/`158.12ms`; `checkout` `111.59ms`/`262.5ms`; `background` `61.69ms`/`210.0ms`)
  - `16` service-to-service edges and `15` pods in `ecommerce` namespace.

## 3. Frontend Live Monitoring Workspace
- Built [MonitoringPage.tsx](file:///c:/Users/vagee/OneDrive/Desktop/CC%20project/frontend/src/pages/MonitoringPage.tsx) with `1m`/`5m`/`15m`/`1h` time windows, 10s auto-refresh, target freshness bar, alerts, historical Recharts time-series, node/pod/chain/edge tables, and strict separation between infrastructure telemetry and synthetic Locust metrics.

## 4. Known Limitations
- Inter-pod network delay is measured via HTTP hop latency; kernel eBPF socket RTT/drop telemetry is not deployed on Kind.
- Kubelet `/metrics/cadvisor` supplies Kubernetes `namespace`/`pod`/`container` labels for containerd pods, while standalone `cadvisor-daemonset` runs with `--store_container_labels=false`.
