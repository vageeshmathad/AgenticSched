# Phase 2 — E-Commerce Microservices Evaluation & Cluster Confirmation

**Date:** 2026-12-14  
**Cluster Decision:** Dedicated Kind cluster `agenticsched` (`1` control-plane + `3` worker nodes), leaving existing `kind` cluster untouched.  
**Application Decision:** Lightweight FastAPI/Python 14-microservice suite modeled on Online Boutique.

---

## 1. Candidate Evaluation Matrix

| Criterion | Google Online Boutique | Weaveworks Sock Shop | TeaStore (Descartes) | Selected: Lightweight Online-Boutique-Aligned FastAPI Suite |
|-----------|------------------------|----------------------|----------------------|-------------------------------------------------------------|
| **Language / Runtime** | Polyglot (Go, C#, Node, Python, Java) | Java (Spring Boot), Go, Node | Java (Tomcat WARs) + MySQL | Python 3.12 + FastAPI + Uvicorn + HTTPX |
| **Estimated Cluster RAM** | ~2.5–3.0 GB | ~3.5–4.5 GB | ~3.0–4.0 GB | **~700 MB** across all 14 services |
| **K8s v1.37 Compatibility** | Good (gRPC-based) | Poor (legacy `extensions/v1beta1` manifests, archived repo) | Moderate (heavy JVM heap tuning needed) | **Native** (clean `apps/v1` + `v1` manifests) |
| **Service Chain Alignment** | Missing `Auth`, `User`, `Inventory`, `Pricing`, `Notification`, and `Background` workers; sequential checkout | Missing `Search`, `Recommendation`, `Inventory`, `Pricing`, `Notification`, and `Background` workers | Missing `Cart`, `Payment`, `Shipping`, `Notification`, and `Background` workers | **Exact 14 services & 5 chains**, including parallel `Payment[Sim] || Shipping` and 4 deferrable `Background` operations |
| **Research Instrumentation** | Requires rebuilding 11 polyglot gRPC images for Phase 5/8/9/10 hooks | Difficult to instrument | Kieker-specific | **Built-in `/healthz`, `/readyz`, request-class headers, deterministic CPU/memory work units, simulated payment, ready for Prometheus `/metrics` (Phase 4)** |

---

## 2. Confirmed Cluster Topology (`kind-agenticsched`)

- **Control Plane:** `agenticsched-control-plane` (1 node)
- **Worker Nodes:** `agenticsched-worker`, `agenticsched-worker2`, `agenticsched-worker3` (3 worker nodes for placement, co-location interference, and migration experiments)
- **Namespace:** `ecommerce`
- **Host Port Mappings:**
  - `127.0.0.1:8080` -> NodePort `30080` (E-Commerce API Gateway)
  - `127.0.0.1:9090` -> NodePort `30090` (Reserved for Phase 4 Prometheus)
