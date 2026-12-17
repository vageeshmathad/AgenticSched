"""Modular Prometheus + Kubernetes telemetry collector and time-window aggregator."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.monitoring import MonitoringSnapshotRecord
from app.monitoring.prometheus_client import PrometheusClient, safe_float
from app.schemas.common import DataProvenance
from app.schemas.monitoring import (
    HistoricalPointOut,
    MonitoringAlertOut,
    MonitoringFreshnessOut,
    MonitoringOverviewResponse,
    MonitoringTargetOut,
    NodeMetricOut,
    PodMetricOut,
    RequestSummaryOut,
    ServiceChainMetricOut,
    ServiceEdgeTrafficOut,
    ServiceMetricOut,
    TimeWindowLiteral,
)
from app.services.service_catalog import MICROSERVICE_BLUEPRINTS, SERVICE_CHAIN_BLUEPRINTS
from app.services.settings_service import get_platform_settings

logger = get_logger("app.monitoring.collector")

WINDOW_CONFIG: dict[TimeWindowLiteral, dict[str, Any]] = {
    "1m": {"rate": "1m", "lookback_min": 15, "step": "15s"},
    "5m": {"rate": "5m", "lookback_min": 30, "step": "30s"},
    "15m": {"rate": "15m", "lookback_min": 60, "step": "60s"},
    "1h": {"rate": "1h", "lookback_min": 180, "step": "120s"},
}

KNOWN_LIMITATIONS: list[str] = [
    "Infrastructure telemetry originates from Prometheus, Node Exporter, and Kubelet cAdvisor.",
    (
        "Application latency & throughput reflect real HTTP calls handled by pods "
        "(separate from Locust client stats)."
    ),
    (
        "Network delay between pods is captured via HTTP hop latency; "
        "kernel eBPF RTT is not installed on Kind."
    ),
]


def _index_by_label(series: list[dict[str, Any]], label_key: str) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for item in series:
        key = item.get("metric", {}).get(label_key)
        val = item.get("value", [None, None])[1]
        if key:
            out[str(key)] = safe_float(val)
    return out


def _single_scalar(series: list[dict[str, Any]]) -> float | None:
    if not series:
        return None
    return safe_float(series[0].get("value", [None, None])[1])


def _k8s_inventory() -> tuple[
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, dict[str, int]],
]:
    """Query live Kubernetes node, pod, and deployment readiness/restarts."""
    settings = get_settings()
    nodes_meta: dict[str, dict[str, Any]] = {}
    pods_meta: dict[str, dict[str, Any]] = {}
    deployments_meta: dict[str, dict[str, int]] = {}

    try:
        cfg = client.Configuration()
        try:
            config.load_incluster_config(client_configuration=cfg)
        except ConfigException:
            config.load_kube_config(
                context=settings.kube_context or None,
                client_configuration=cfg,
            )
        cfg.retries = 0
        api_client = client.ApiClient(configuration=cfg)
        core_v1 = client.CoreV1Api(api_client=api_client)
        apps_v1 = client.AppsV1Api(api_client=api_client)

        for n in core_v1.list_node(_request_timeout=(2.0, 5.0)).items:
            labels = n.metadata.labels or {}
            role = "worker"
            for lk in labels:
                if lk.startswith("node-role.kubernetes.io/"):
                    role = lk.split("/", 1)[1] or "control-plane"
                    break
            ready = any(
                c.type == "Ready" and c.status == "True"
                for c in (n.status.conditions if n.status and n.status.conditions else [])
            )
            nodes_meta[n.metadata.name] = {"role": role, "ready": ready}

        for p in core_v1.list_namespaced_pod(
            namespace=settings.kube_namespace,
            _request_timeout=(2.0, 5.0),
        ).items:
            statuses = (
                p.status.container_statuses if p.status and p.status.container_statuses else []
            )
            restarts = sum(int(cs.restart_count or 0) for cs in statuses)
            ready = bool(statuses) and all(bool(cs.ready) for cs in statuses)
            svc_label = (p.metadata.labels or {}).get("app", p.metadata.name.split("-")[0])
            pods_meta[p.metadata.name] = {
                "service": svc_label,
                "node": p.spec.node_name if p.spec else None,
                "phase": p.status.phase if p.status and p.status.phase else "Unknown",
                "ready": ready,
                "restarts": restarts,
            }

        for d in apps_v1.list_namespaced_deployment(
            namespace=settings.kube_namespace,
            _request_timeout=(2.0, 5.0),
        ).items:
            deployments_meta[d.metadata.name] = {
                "desired": int(d.spec.replicas or 0) if d.spec else 0,
                "ready": int(d.status.ready_replicas or 0) if d.status else 0,
            }
    except Exception as exc:
        logger.info("K8s inventory unavailable during monitoring sweep", extra={"reason": str(exc)})

    return nodes_meta, pods_meta, deployments_meta


def _collect_targets_and_freshness(
    prom: PrometheusClient,
    now: datetime,
) -> tuple[list[MonitoringTargetOut], MonitoringFreshnessOut]:
    warnings: list[str] = []
    try:
        raw_targets = prom.get_targets()
    except Exception as exc:
        warnings.append(f"Prometheus unreachable: {type(exc).__name__}")
        return [], MonitoringFreshnessOut(
            prometheus_reachable=False,
            prometheus_url=prom.base_url,
            targets_up=0,
            targets_down=0,
            targets_total=0,
            latest_scrape_age_sec=None,
            fresh=False,
            collected_at=now,
            warnings=warnings,
        )

    targets: list[MonitoringTargetOut] = []
    ages: list[float] = []
    for t in raw_targets:
        health_raw = str(t.get("health", "unknown")).lower()
        health: str = health_raw if health_raw in ("up", "down") else "unknown"
        last_scrape = t.get("lastScrape")
        if last_scrape and not str(last_scrape).startswith("0001-"):
            try:
                parsed = datetime.fromisoformat(str(last_scrape).replace("Z", "+00:00"))
                ages.append(max(0.0, (now - parsed).total_seconds()))
            except ValueError:
                pass
        targets.append(
            MonitoringTargetOut(
                job=str(t.get("labels", {}).get("job", "unknown")),
                instance=str(t.get("labels", {}).get("instance", t.get("scrapeUrl", ""))),
                health=health,  # type: ignore[arg-type]
                last_scrape=last_scrape,
                last_error=t.get("lastError") or None,
                scrape_interval=t.get("scrapeInterval"),
            )
        )

    up_count = sum(1 for t in targets if t.health == "up")
    down_count = sum(1 for t in targets if t.health == "down")
    latest_age = round(min(ages), 1) if ages else None
    fresh = up_count > 0 and (latest_age is None or latest_age <= 45.0)

    if down_count > 0:
        warnings.append(f"{down_count} Prometheus scrape target(s) reporting DOWN.")
    if latest_age is not None and latest_age > 45.0:
        warnings.append(f"Latest Prometheus scrape is stale ({latest_age}s old).")

    return targets, MonitoringFreshnessOut(
        prometheus_reachable=True,
        prometheus_url=prom.base_url,
        targets_up=up_count,
        targets_down=down_count,
        targets_total=len(targets),
        latest_scrape_age_sec=latest_age,
        fresh=fresh,
        collected_at=now,
        warnings=warnings,
    )


def _collect_nodes(
    prom: PrometheusClient,
    rate_win: str,
    nodes_meta: dict[str, dict[str, Any]],
) -> list[NodeMetricOut]:
    cpu_q = (
        f'100 - (avg by (node) (rate(node_cpu_seconds_total{{mode="idle"}}[{rate_win}])) * 100)'
    )
    cpu_by_node = _index_by_label(prom.instant_query(cpu_q), "node")
    mem_pct_by_node = _index_by_label(
        prom.instant_query(
            "(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100"
        ),
        "node",
    )
    mem_total_mb = _index_by_label(
        prom.instant_query("node_memory_MemTotal_bytes / 1048576"),
        "node",
    )
    mem_avail_mb = _index_by_label(
        prom.instant_query("node_memory_MemAvailable_bytes / 1048576"),
        "node",
    )
    net_rx_q = (
        f'sum by (node) (rate(node_network_receive_bytes_total{{device!="lo"}}[{rate_win}]))'
    )
    net_tx_q = (
        f'sum by (node) (rate(node_network_transmit_bytes_total{{device!="lo"}}[{rate_win}]))'
    )
    net_rx = _index_by_label(prom.instant_query(net_rx_q), "node")
    net_tx = _index_by_label(prom.instant_query(net_tx_q), "node")
    disk_r = _index_by_label(
        prom.instant_query(
            f"sum by (node) (rate(node_disk_read_bytes_total[{rate_win}]))"
        ),
        "node",
    )
    disk_w = _index_by_label(
        prom.instant_query(
            f"sum by (node) (rate(node_disk_written_bytes_total[{rate_win}]))"
        ),
        "node",
    )

    all_names = sorted(
        set(nodes_meta.keys()) | set(cpu_by_node.keys()) | set(mem_pct_by_node.keys())
    )
    out: list[NodeMetricOut] = []
    for name in all_names:
        meta = nodes_meta.get(name, {})
        tot = mem_total_mb.get(name)
        avail = mem_avail_mb.get(name)
        used = round(tot - avail, 1) if (tot is not None and avail is not None) else None
        cpu_val = cpu_by_node.get(name)
        mem_val = mem_pct_by_node.get(name)
        rx_val = net_rx.get(name)
        tx_val = net_tx.get(name)
        dr_val = disk_r.get(name)
        dw_val = disk_w.get(name)
        out.append(
            NodeMetricOut(
                node=name,
                role=str(meta.get("role", "worker")),
                ready=bool(meta.get("ready", name in cpu_by_node)),
                cpu_percent=round(cpu_val, 2) if cpu_val is not None else None,
                memory_percent=round(mem_val, 2) if mem_val is not None else None,
                memory_used_mb=used,
                memory_total_mb=round(tot, 1) if tot is not None else None,
                network_rx_bps=round(rx_val, 1) if rx_val is not None else None,
                network_tx_bps=round(tx_val, 1) if tx_val is not None else None,
                disk_read_bps=round(dr_val, 1) if dr_val is not None else None,
                disk_write_bps=round(dw_val, 1) if dw_val is not None else None,
            )
        )
    return out


def _collect_pods(
    prom: PrometheusClient,
    rate_win: str,
    pods_meta: dict[str, dict[str, Any]],
) -> list[PodMetricOut]:
    ns = get_settings().kube_namespace
    cad_sel = f'job="kubernetes-cadvisor",namespace="{ns}",container!="",container!="POD"'
    net_sel = f'job="kubernetes-cadvisor",namespace="{ns}"'

    cpu_by_pod = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (rate(container_cpu_usage_seconds_total{{{cad_sel}}}[{rate_win}]))"
        ),
        "pod",
    )
    mem_by_pod = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (container_memory_working_set_bytes{{{cad_sel}}}) / 1048576"
        ),
        "pod",
    )
    net_rx = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (rate(container_network_receive_bytes_total{{{net_sel}}}[{rate_win}]))"
        ),
        "pod",
    )
    net_tx = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (rate(container_network_transmit_bytes_total{{{net_sel}}}[{rate_win}]))"
        ),
        "pod",
    )
    fs_r = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (rate(container_fs_reads_bytes_total{{{cad_sel}}}[{rate_win}]))"
        ),
        "pod",
    )
    fs_w = _index_by_label(
        prom.instant_query(
            f"sum by (pod) (rate(container_fs_writes_bytes_total{{{cad_sel}}}[{rate_win}]))"
        ),
        "pod",
    )

    pod_names = sorted(pods_meta.keys()) if pods_meta else sorted(set(mem_by_pod.keys()))
    out: list[PodMetricOut] = []
    for name in pod_names:
        meta = pods_meta.get(name, {})
        c_val = cpu_by_pod.get(name)
        m_val = mem_by_pod.get(name)
        rx_val = net_rx.get(name)
        tx_val = net_tx.get(name)
        fr_val = fs_r.get(name)
        fw_val = fs_w.get(name)
        out.append(
            PodMetricOut(
                pod=name,
                service=str(meta.get("service", name.split("-")[0])),
                node=meta.get("node"),
                phase=str(meta.get("phase", "Unknown")),
                ready=bool(meta.get("ready", False)),
                restarts=int(meta.get("restarts", 0)),
                cpu_cores=round(c_val, 4) if c_val is not None else None,
                memory_mb=round(m_val, 2) if m_val is not None else None,
                network_rx_bps=round(rx_val, 1) if rx_val is not None else None,
                network_tx_bps=round(tx_val, 1) if tx_val is not None else None,
                fs_read_bps=round(fr_val, 1) if fr_val is not None else None,
                fs_write_bps=round(fw_val, 1) if fw_val is not None else None,
            )
        )
    return out


def _collect_services_and_chains(
    prom: PrometheusClient,
    rate_win: str,
    deployments_meta: dict[str, dict[str, int]],
    checkout_sla_ms: int,
) -> tuple[
    list[ServiceMetricOut],
    list[ServiceChainMetricOut],
    list[ServiceEdgeTrafficOut],
    RequestSummaryOut,
]:
    req_count = _index_by_label(
        prom.instant_query("sum by (service) (ecommerce_http_requests_total)"),
        "service",
    )
    rps_by_svc = _index_by_label(
        prom.instant_query(f"sum by (service) (rate(ecommerce_http_requests_total[{rate_win}]))"),
        "service",
    )
    err_count = _index_by_label(
        prom.instant_query(
            'sum by (service) (ecommerce_http_requests_total{status_code=~"4..|5.."})'
        ),
        "service",
    )
    err_rate_q = (
        "sum by (service) "
        f'(rate(ecommerce_http_requests_total{{status_code=~"4..|5.."}}[{rate_win}]))'
        f" / clamp_min(sum by (service) (rate(ecommerce_http_requests_total[{rate_win}])), 1e-9)"
    )
    err_rate_by_svc = _index_by_label(prom.instant_query(err_rate_q), "service")
    mean_q = (
        f"(sum by (service) (rate(ecommerce_http_request_duration_seconds_sum[{rate_win}]))"
        f" / sum by (service) (rate(ecommerce_http_request_duration_seconds_count[{rate_win}])))"
        " * 1000"
    )
    mean_ms_by_svc = _index_by_label(prom.instant_query(mean_q), "service")
    p95_q = (
        "histogram_quantile(0.95, sum by (service, le) "
        f"(rate(ecommerce_http_request_duration_seconds_bucket[{rate_win}]))) * 1000"
    )
    p95_ms_by_svc = _index_by_label(prom.instant_query(p95_q), "service")
    in_flight_by_svc = _index_by_label(
        prom.instant_query("sum by (service) (ecommerce_http_requests_in_flight)"),
        "service",
    )

    services: list[ServiceMetricOut] = []
    for bp in MICROSERVICE_BLUEPRINTS:
        if bp.id == "redis":
            continue
        dep = deployments_meta.get(bp.id, {})
        rc = req_count.get(bp.id)
        ec = err_count.get(bp.id)
        if rc is not None and ec is None:
            ec = 0.0
        er = err_rate_by_svc.get(bp.id)
        if rps_by_svc.get(bp.id) is not None and (rps_by_svc[bp.id] or 0.0) > 0 and er is None:
            er = 0.0
        rps_v = rps_by_svc.get(bp.id)
        mean_v = mean_ms_by_svc.get(bp.id)
        p95_v = p95_ms_by_svc.get(bp.id)
        inf_v = in_flight_by_svc.get(bp.id)
        services.append(
            ServiceMetricOut(
                service=bp.id,
                desired_replicas=dep.get("desired", 1),
                ready_replicas=dep.get("ready", 0),
                request_count=round(rc, 0) if rc is not None else None,
                rps=round(rps_v, 2) if rps_v is not None else None,
                mean_latency_ms=round(mean_v, 2) if mean_v is not None else None,
                p95_latency_ms=round(p95_v, 2) if p95_v is not None else None,
                error_count=round(ec, 0) if ec is not None else None,
                error_rate=round(er, 4) if er is not None else None,
                in_flight=round(inf_v, 0) if inf_v is not None else None,
            )
        )

    chain_count = _index_by_label(
        prom.instant_query("sum by (chain) (ecommerce_service_chain_duration_seconds_count)"),
        "chain",
    )
    chain_rps = _index_by_label(
        prom.instant_query(
            f"sum by (chain) (rate(ecommerce_service_chain_duration_seconds_count[{rate_win}]))"
        ),
        "chain",
    )
    chain_mean_q = (
        f"(sum by (chain) (rate(ecommerce_service_chain_duration_seconds_sum[{rate_win}]))"
        f" / sum by (chain) (rate(ecommerce_service_chain_duration_seconds_count[{rate_win}])))"
        " * 1000"
    )
    chain_mean = _index_by_label(prom.instant_query(chain_mean_q), "chain")
    chain_p95_q = (
        "histogram_quantile(0.95, sum by (chain, le) "
        f"(rate(ecommerce_service_chain_duration_seconds_bucket[{rate_win}]))) * 1000"
    )
    chain_p95 = _index_by_label(prom.instant_query(chain_p95_q), "chain")

    chains: list[ServiceChainMetricOut] = []
    for cb in SERVICE_CHAIN_BLUEPRINTS:
        target_sla = checkout_sla_ms if cb.id == "checkout" else cb.target_sla_ms
        p95_val = chain_p95.get(cb.id)
        cnt_val = chain_count.get(cb.id)
        rps_val = chain_rps.get(cb.id)
        mean_val = chain_mean.get(cb.id)
        breached = bool(target_sla and p95_val is not None and p95_val > target_sla)
        chains.append(
            ServiceChainMetricOut(
                chain=cb.id,
                priority_class=cb.priority_class,
                sla_target_ms=target_sla,
                request_count=round(cnt_val, 0) if cnt_val is not None else None,
                rps=round(rps_val, 2) if rps_val is not None else None,
                mean_latency_ms=round(mean_val, 2) if mean_val is not None else None,
                p95_latency_ms=round(p95_val, 2) if p95_val is not None else None,
                sla_breached=breached,
            )
        )

    edge_totals = prom.instant_query(
        "sum by (source_service, target_service) (ecommerce_downstream_requests_total)"
    )
    edge_rate_q = (
        "sum by (source_service, target_service) "
        f"(rate(ecommerce_downstream_requests_total[{rate_win}]))"
    )
    edge_rates = prom.instant_query(edge_rate_q)
    edge_err_q = (
        "sum by (source_service, target_service) "
        '(ecommerce_downstream_requests_total{status_code!~"2.."})'
    )
    edge_errors = prom.instant_query(edge_err_q)
    rate_map = {
        (r["metric"]["source_service"], r["metric"]["target_service"]): safe_float(r["value"][1])
        for r in edge_rates
        if "source_service" in r.get("metric", {}) and "target_service" in r.get("metric", {})
    }
    err_map = {
        (r["metric"]["source_service"], r["metric"]["target_service"]): safe_float(r["value"][1])
        for r in edge_errors
        if "source_service" in r.get("metric", {}) and "target_service" in r.get("metric", {})
    }
    edges: list[ServiceEdgeTrafficOut] = []
    for item in edge_totals:
        m = item.get("metric", {})
        src = m.get("source_service")
        dst = m.get("target_service")
        cnt = safe_float(item.get("value", [None, None])[1])
        if src and dst and cnt is not None:
            r_val = rate_map.get((src, dst))
            e_val = err_map.get((src, dst))
            edges.append(
                ServiceEdgeTrafficOut(
                    source_service=src,
                    target_service=dst,
                    request_count=round(cnt, 0),
                    rps=round(r_val, 2) if r_val is not None else None,
                    error_count=round(e_val or 0.0, 0),
                )
            )
    edges.sort(key=lambda e: e.request_count, reverse=True)

    gw_total = _single_scalar(
        prom.instant_query('sum(ecommerce_http_requests_total{service="gateway"})')
    )
    gw_rps_q = f'sum(rate(ecommerce_http_requests_total{{service="gateway"}}[{rate_win}]))'
    gw_rps = _single_scalar(prom.instant_query(gw_rps_q))
    gw_mean_q = (
        '(sum(rate(ecommerce_http_request_duration_seconds_sum{service="gateway"}'
        f"[{rate_win}])) / sum(rate(ecommerce_http_request_duration_seconds_count"
        f'{{service="gateway"}}[{rate_win}]))) * 1000'
    )
    gw_mean = _single_scalar(prom.instant_query(gw_mean_q))
    gw_p95_q = (
        "histogram_quantile(0.95, sum by (le) "
        '(rate(ecommerce_http_request_duration_seconds_bucket{service="gateway"}'
        f"[{rate_win}]))) * 1000"
    )
    gw_p95 = _single_scalar(prom.instant_query(gw_p95_q))
    gw_err = _single_scalar(
        prom.instant_query(
            'sum(ecommerce_http_requests_total{service="gateway",status_code=~"4..|5.."})'
        )
    )
    if gw_total is not None and gw_err is None:
        gw_err = 0.0
    gw_err_rate = (
        round(gw_err / gw_total, 4)
        if (gw_total is not None and gw_total > 0 and gw_err is not None)
        else (0.0 if gw_total == 0 else None)
    )

    summary = RequestSummaryOut(
        window=rate_win,  # type: ignore[arg-type]
        total_requests=round(gw_total, 0) if gw_total is not None else None,
        throughput_rps=round(gw_rps, 2) if gw_rps is not None else None,
        mean_latency_ms=round(gw_mean, 2) if gw_mean is not None else None,
        p95_latency_ms=round(gw_p95, 2) if gw_p95 is not None else None,
        error_count=round(gw_err, 0) if gw_err is not None else None,
        error_rate=gw_err_rate,
        provenance=DataProvenance.ACTUAL if gw_total is not None else DataProvenance.UNAVAILABLE,
    )
    return services, chains, edges, summary


def _query_prom_history(
    prom: PrometheusClient,
    window: TimeWindowLiteral,
) -> list[HistoricalPointOut]:
    cfg = WINDOW_CONFIG[window]
    end = datetime.now(UTC)
    start = end - timedelta(minutes=cfg["lookback_min"])
    step = cfg["step"]
    rate_win = cfg["rate"]

    cpu_series = prom.range_query(
        f'100 - (avg(rate(node_cpu_seconds_total{{mode="idle"}}[{rate_win}])) * 100)',
        start,
        end,
        step=step,
    )
    mem_series = prom.range_query(
        "avg((1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100)",
        start,
        end,
        step=step,
    )
    rps_series = prom.range_query(
        f'sum(rate(ecommerce_http_requests_total{{service="gateway"}}[{rate_win}]))',
        start,
        end,
        step=step,
    )
    mean_hist_q = (
        '(sum(rate(ecommerce_http_request_duration_seconds_sum{service="gateway"}'
        f"[{rate_win}])) / sum(rate(ecommerce_http_request_duration_seconds_count"
        f'{{service="gateway"}}[{rate_win}]))) * 1000'
    )
    mean_series = prom.range_query(mean_hist_q, start, end, step=step)
    p95_hist_q = (
        "histogram_quantile(0.95, sum by (le) "
        '(rate(ecommerce_http_request_duration_seconds_bucket{service="gateway"}'
        f"[{rate_win}]))) * 1000"
    )
    p95_series = prom.range_query(p95_hist_q, start, end, step=step)

    by_ts: dict[int, dict[str, float | None]] = {}

    def _merge(series: list[dict[str, Any]], field: str) -> None:
        if not series:
            return
        for ts_raw, val_raw in series[0].get("values", []):
            ts_int = int(float(ts_raw))
            bucket = by_ts.setdefault(ts_int, {})
            val = safe_float(val_raw)
            bucket[field] = round(val, 2) if val is not None else None

    _merge(cpu_series, "cpu_percent")
    _merge(mem_series, "memory_percent")
    _merge(rps_series, "rps")
    _merge(mean_series, "mean_latency_ms")
    _merge(p95_series, "p95_latency_ms")

    return [
        HistoricalPointOut(
            timestamp=datetime.fromtimestamp(ts, tz=UTC),
            cpu_percent=vals.get("cpu_percent"),
            memory_percent=vals.get("memory_percent"),
            rps=vals.get("rps"),
            mean_latency_ms=vals.get("mean_latency_ms"),
            p95_latency_ms=vals.get("p95_latency_ms"),
        )
        for ts, vals in sorted(by_ts.items())
    ]


def _build_alerts(
    freshness: MonitoringFreshnessOut,
    nodes: list[NodeMetricOut],
    pods: list[PodMetricOut],
    chains: list[ServiceChainMetricOut],
    summary: RequestSummaryOut,
) -> list[MonitoringAlertOut]:
    alerts: list[MonitoringAlertOut] = []
    if not freshness.prometheus_reachable:
        alerts.append(
            MonitoringAlertOut(
                severity="critical",
                source="prometheus",
                title="Prometheus unreachable",
                detail=f"Unable to reach Prometheus at {freshness.prometheus_url}.",
            )
        )
        return alerts

    if freshness.targets_down > 0:
        alerts.append(
            MonitoringAlertOut(
                severity="warning",
                source="prometheus",
                title="Scrape target(s) down",
                detail=f"{freshness.targets_down} of {freshness.targets_total} targets are down.",
            )
        )

    for node in nodes:
        if not node.ready:
            alerts.append(
                MonitoringAlertOut(
                    severity="critical",
                    source="kubernetes",
                    title=f"Node {node.node} NotReady",
                    detail="Kubernetes node condition Ready is False.",
                )
            )
        elif node.cpu_percent is not None and node.cpu_percent > 85.0:
            alerts.append(
                MonitoringAlertOut(
                    severity="warning",
                    source="node-exporter",
                    title=f"High CPU on {node.node}",
                    detail=f"Node CPU utilization at {node.cpu_percent}%.",
                )
            )

    for pod in pods:
        if not pod.ready or pod.restarts > 0:
            alerts.append(
                MonitoringAlertOut(
                    severity="warning" if pod.ready else "critical",
                    source="kubernetes",
                    title=f"Pod health alert: {pod.pod}",
                    detail=f"phase={pod.phase}, ready={pod.ready}, restarts={pod.restarts}",
                )
            )

    for ch in chains:
        if ch.sla_breached:
            alerts.append(
                MonitoringAlertOut(
                    severity="warning",
                    source="service-chain",
                    title=f"{ch.chain} SLA exceeded",
                    detail=f"P95={ch.p95_latency_ms}ms > target {ch.sla_target_ms}ms",
                )
            )

    if summary.error_rate is not None and summary.error_rate > 0.05:
        alerts.append(
            MonitoringAlertOut(
                severity="warning",
                source="gateway",
                title="Elevated HTTP error rate",
                detail=f"Gateway error rate is {(summary.error_rate * 100):.2f}%.",
            )
        )

    return alerts


def collect_monitoring_snapshot(
    db: Session,
    window: TimeWindowLiteral = "5m",
    *,
    persist: bool = False,
    prom_client: PrometheusClient | None = None,
) -> MonitoringOverviewResponse:
    """Collect live infrastructure + application telemetry and optionally persist snapshot."""
    prom = prom_client or PrometheusClient()
    now = datetime.now(UTC)
    rate_win = WINDOW_CONFIG[window]["rate"]

    targets, freshness = _collect_targets_and_freshness(prom, now)
    nodes_meta, pods_meta, deployments_meta = _k8s_inventory()
    checkout_sla_ms = get_platform_settings(db).checkout_sla_ms

    if not freshness.prometheus_reachable:
        # Still report real K8s nodes/pods inventory if K8s is reachable, with metric fields None
        nodes = [
            NodeMetricOut(node=n, role=m["role"], ready=m["ready"])
            for n, m in sorted(nodes_meta.items())
        ]
        pods = [
            PodMetricOut(
                pod=p,
                service=m["service"],
                node=m["node"],
                phase=m["phase"],
                ready=m["ready"],
                restarts=m["restarts"],
            )
            for p, m in sorted(pods_meta.items())
        ]
        summary = RequestSummaryOut(window=window, provenance=DataProvenance.UNAVAILABLE)
        alerts = _build_alerts(freshness, nodes, pods, [], summary)
        # Load any persisted historical points from SQLite
        persisted = db.scalars(
            select(MonitoringSnapshotRecord)
            .order_by(desc(MonitoringSnapshotRecord.recorded_at))
            .limit(40)
        ).all()
        history = [
            HistoricalPointOut(
                timestamp=r.recorded_at,
                cpu_percent=r.cluster_cpu_percent,
                memory_percent=r.cluster_memory_percent,
                rps=r.total_rps,
                mean_latency_ms=r.mean_latency_ms,
                p95_latency_ms=r.p95_latency_ms,
                error_rate=r.error_rate,
            )
            for r in reversed(persisted)
        ]
        return MonitoringOverviewResponse(
            window=window,
            provenance=DataProvenance.UNAVAILABLE,
            freshness=freshness,
            cluster_summary=summary,
            nodes=nodes,
            pods=pods,
            targets=targets,
            history=history,
            alerts=alerts,
            limitations=KNOWN_LIMITATIONS,
        )

    nodes = _collect_nodes(prom, rate_win, nodes_meta)
    pods = _collect_pods(prom, rate_win, pods_meta)
    services, chains, edges, summary = _collect_services_and_chains(
        prom,
        rate_win,
        deployments_meta,
        checkout_sla_ms,
    )
    history = _query_prom_history(prom, window)

    cpu_vals = [n.cpu_percent for n in nodes if n.cpu_percent is not None]
    mem_vals = [n.memory_percent for n in nodes if n.memory_percent is not None]
    rx_vals = [n.network_rx_bps for n in nodes if n.network_rx_bps is not None]
    tx_vals = [n.network_tx_bps for n in nodes if n.network_tx_bps is not None]

    cluster_cpu = round(sum(cpu_vals) / len(cpu_vals), 2) if cpu_vals else None
    cluster_mem = round(sum(mem_vals) / len(mem_vals), 2) if mem_vals else None
    cluster_rx = round(sum(rx_vals), 1) if rx_vals else None
    cluster_tx = round(sum(tx_vals), 1) if tx_vals else None

    alerts = _build_alerts(freshness, nodes, pods, chains, summary)

    response = MonitoringOverviewResponse(
        window=window,
        provenance=DataProvenance.ACTUAL,
        freshness=freshness,
        cluster_summary=summary,
        cluster_cpu_percent=cluster_cpu,
        cluster_memory_percent=cluster_mem,
        cluster_network_rx_bps=cluster_rx,
        cluster_network_tx_bps=cluster_tx,
        nodes=nodes,
        pods=pods,
        services=services,
        chains=chains,
        service_edges=edges,
        targets=targets,
        history=history,
        alerts=alerts,
        limitations=KNOWN_LIMITATIONS,
    )

    if persist:
        record = MonitoringSnapshotRecord(
            recorded_at=now,
            prometheus_reachable=freshness.prometheus_reachable,
            targets_up=freshness.targets_up,
            targets_total=freshness.targets_total,
            cluster_cpu_percent=cluster_cpu,
            cluster_memory_percent=cluster_mem,
            total_rps=summary.throughput_rps,
            mean_latency_ms=summary.mean_latency_ms,
            p95_latency_ms=summary.p95_latency_ms,
            error_rate=summary.error_rate,
            payload_json=json.dumps(
                {
                    "window": window,
                    "node_count": len(nodes),
                    "pod_count": len(pods),
                }
            ),
        )
        db.add(record)
        db.commit()

    return response
