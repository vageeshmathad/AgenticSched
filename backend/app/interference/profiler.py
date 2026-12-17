"""Controlled experimental profiler measuring isolated vs co-located slowdowns."""

import asyncio
import json
import statistics
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.interference.ewma import apply_ewma_update
from app.models.interference import (
    InterferenceExperimentRecord,
    InterferencePairMeasurementRecord,
    PerformanceResourceSampleRecord,
)
from app.monitoring.prometheus_client import PrometheusClient, safe_float
from app.schemas.interference import (
    EwmaUpdateRequest,
    InterferenceExperimentStartRequest,
)
from app.services.system_service import record_audit_event

logger = get_logger("app.interference.profiler")

GATEWAY_URL = get_settings().gateway_url

_STOP_EVENTS: dict[str, threading.Event] = {}


def _request_spec(workload: str, intensity: int) -> tuple[str, str, dict[str, Any] | None]:
    if workload == "checkout":
        return "POST", "/api/checkout", {"user_id": "usr-001", "payment_method": "simulated_card"}
    if workload == "cart":
        return (
            "POST",
            "/api/cart",
            {"user_id": "usr-001", "sku": "SKU-101", "qty": 1, "token": "tok-usr-001"},
        )
    if workload == "browse":
        return "GET", "/api/browse?q=keyboard", None
    if workload == "login":
        return "POST", "/api/login", {"email": "alice@example.com"}
    return (
        "POST",
        "/api/background/run",
        {"job_type": workload, "batch_size": 25, "intensity": intensity},
    )


async def _run_burst(
    workload: str,
    *,
    concurrency: int,
    duration_sec: int,
    intensity: int,
    base_url: str = GATEWAY_URL,
) -> dict[str, Any]:
    """Execute bounded concurrent requests over duration_sec and return latency stats."""
    method, path, body = _request_spec(workload, intensity)
    latencies_ms: list[float] = []
    failures = 0
    total = 0
    stop_at = time.perf_counter() + duration_sec

    async with httpx.AsyncClient(base_url=base_url, timeout=8.0) as client:
        async def _worker() -> None:
            nonlocal failures, total
            while time.perf_counter() < stop_at:
                t0 = time.perf_counter()
                try:
                    resp = await client.request(
                        method,
                        path,
                        json=body,
                        headers={"X-Request-Class": workload},
                    )
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    total += 1
                    if resp.status_code < 400:
                        latencies_ms.append(dt_ms)
                    else:
                        failures += 1
                except Exception:
                    total += 1
                    failures += 1

        await asyncio.gather(*[_worker() for _ in range(concurrency)])

    if not latencies_ms:
        return {
            "samples": 0,
            "mean_ms": 0.0,
            "median_ms": 0.0,
            "p95_ms": 0.0,
            "std_ms": 0.0,
            "rps": 0.0,
            "failure_rate": 1.0 if total > 0 else 0.0,
        }

    lat_sorted = sorted(latencies_ms)
    p95_idx = min(len(lat_sorted) - 1, max(0, int(0.95 * len(lat_sorted)) - 1))
    return {
        "samples": len(lat_sorted),
        "mean_ms": round(statistics.fmean(lat_sorted), 2),
        "median_ms": round(statistics.median(lat_sorted), 2),
        "p95_ms": round(lat_sorted[p95_idx], 2),
        "std_ms": round(statistics.pstdev(lat_sorted), 2) if len(lat_sorted) > 1 else 0.0,
        "rps": round(len(lat_sorted) / max(0.5, float(duration_sec)), 2),
        "failure_rate": round(failures / max(1, total), 4),
    }


async def _run_colocated_burst(
    target_a: str,
    interferer_b: str,
    *,
    concurrency: int,
    duration_sec: int,
    intensity: int,
    base_url: str = GATEWAY_URL,
) -> tuple[dict[str, Any], dict[str, Any]]:
    return await asyncio.gather(
        _run_burst(
            target_a,
            concurrency=concurrency,
            duration_sec=duration_sec,
            intensity=intensity,
            base_url=base_url,
        ),
        _run_burst(
            interferer_b,
            concurrency=max(2, concurrency),
            duration_sec=duration_sec,
            intensity=intensity,
            base_url=base_url,
        ),
    )


def _sample_node_and_pod_resources(
    prom: PrometheusClient,
    node_name: str,
    service: str,
) -> tuple[float | None, float | None, float | None, float | None]:
    """Query node CPU%, service pod CPU cores, memory MB, and CFS throttling ratio."""
    try:
        if not prom.is_ready():
            return None, None, None, None
        node_cpu_res = prom.instant_query(
            f'100 - (avg(rate(node_cpu_seconds_total{{node="{node_name}",mode="idle"}}[1m])) * 100)'
        )
        node_cpu = safe_float(node_cpu_res[0]["value"][1]) if node_cpu_res else None

        cad_sel = (
            f'job="kubernetes-cadvisor",namespace="ecommerce",pod=~"{service}-.*",'
            'container!="",container!="POD"'
        )
        pod_cpu_res = prom.instant_query(
            f"sum(rate(container_cpu_usage_seconds_total{{{cad_sel}}}[1m]))"
        )
        pod_cpu = safe_float(pod_cpu_res[0]["value"][1]) if pod_cpu_res else None

        pod_mem_res = prom.instant_query(
            f"sum(container_memory_working_set_bytes{{{cad_sel}}}) / 1048576"
        )
        pod_mem = safe_float(pod_mem_res[0]["value"][1]) if pod_mem_res else None

        throt_sel = f'job="kubernetes-cadvisor",namespace="ecommerce",pod=~"{service}-.*"'
        throt_q = (
            f"sum(rate(container_cpu_cfs_throttled_periods_total{{{throt_sel}}}[1m])) / "
            f"clamp_min(sum(rate(container_cpu_cfs_periods_total{{{throt_sel}}}[1m])), 1e-6)"
        )
        throt_res = prom.instant_query(throt_q)
        throttled = safe_float(throt_res[0]["value"][1]) if throt_res else None
        return node_cpu, pod_cpu, pod_mem, throttled
    except Exception:
        return None, None, None, None


def execute_experiment_worker(
    exp_id: str,
    req: InterferenceExperimentStartRequest,
    stop_event: threading.Event,
    *,
    base_url: str = GATEWAY_URL,
) -> None:
    """Execute controlled A-alone, B-alone, and A+B co-located profiling across pairs."""
    prom = PrometheusClient()
    with SessionLocal() as db:
        exp = db.get(InterferenceExperimentRecord, exp_id)
        if exp is None:
            return
        try:
            pairs = [(a, b) for a in req.targets for b in req.interferers if a != b]
            for idx, (target_a, interferer_b) in enumerate(pairs):
                if stop_event.is_set():
                    exp.status = "stopped"
                    exp.ended_at = datetime.now(UTC)
                    db.commit()
                    return

                # Warm-up
                if req.warmup_sec > 0:
                    asyncio.run(
                        _run_burst(
                            target_a,
                            concurrency=2,
                            duration_sec=req.warmup_sec,
                            intensity=req.intensity,
                            base_url=base_url,
                        )
                    )

                a_means, a_meds, a_p95s, a_rps, a_fails = [], [], [], [], []
                b_means = []
                ab_means, ab_meds, ab_p95s, ab_rps, ab_fails = [], [], [], [], []
                ba_means = []
                total_samples = 0

                node_cpu_before, cpu_a, mem_a, _ = _sample_node_and_pod_resources(
                    prom, req.target_node, target_a
                )

                for _rep in range(req.repetitions):
                    if stop_event.is_set():
                        break
                    res_a = asyncio.run(
                        _run_burst(
                            target_a,
                            concurrency=req.concurrency,
                            duration_sec=req.measure_sec,
                            intensity=req.intensity,
                            base_url=base_url,
                        )
                    )
                    res_b = asyncio.run(
                        _run_burst(
                            interferer_b,
                            concurrency=max(2, req.concurrency),
                            duration_sec=req.measure_sec,
                            intensity=req.intensity,
                            base_url=base_url,
                        )
                    )
                    res_ab, res_ba = asyncio.run(
                        _run_colocated_burst(
                            target_a,
                            interferer_b,
                            concurrency=req.concurrency,
                            duration_sec=req.measure_sec,
                            intensity=req.intensity,
                            base_url=base_url,
                        )
                    )
                    if res_a["samples"] > 0 and res_ab["samples"] > 0:
                        a_means.append(res_a["mean_ms"])
                        a_meds.append(res_a["median_ms"])
                        a_p95s.append(res_a["p95_ms"])
                        a_rps.append(res_a["rps"])
                        a_fails.append(res_a["failure_rate"])

                        ab_means.append(res_ab["mean_ms"])
                        ab_meds.append(res_ab["median_ms"])
                        ab_p95s.append(res_ab["p95_ms"])
                        ab_rps.append(res_ab["rps"])
                        ab_fails.append(res_ab["failure_rate"])

                        if res_b["samples"] > 0 and res_ba["samples"] > 0:
                            b_means.append(res_b["mean_ms"])
                            ba_means.append(res_ba["mean_ms"])

                        total_samples += res_a["samples"] + res_ab["samples"]

                node_cpu_after, cpu_ab, mem_ab, throt_ab = _sample_node_and_pod_resources(
                    prom, req.target_node, target_a
                )
                bg_delta = (
                    round(node_cpu_after - node_cpu_before, 2)
                    if (node_cpu_before is not None and node_cpu_after is not None)
                    else None
                )

                if a_means and ab_means:
                    t_a = statistics.fmean(a_means)
                    t_ab = statistics.fmean(ab_means)
                    s_ab = round((t_ab - t_a) / max(0.01, t_a), 4)
                    s_ba: float | None = None
                    if b_means and ba_means:
                        t_b = statistics.fmean(b_means)
                        t_ba = statistics.fmean(ba_means)
                        s_ba = round((t_ba - t_b) / max(0.01, t_b), 4)

                    ab_std = (
                        round(statistics.pstdev(ab_means), 2) if len(ab_means) > 1 else 0.0
                    )
                    a_std = (
                        round(statistics.pstdev(a_means), 2) if len(a_means) > 1 else 0.0
                    )

                    rec = InterferencePairMeasurementRecord(
                        experiment_id=exp_id,
                        target_service=target_a,
                        interferer=interferer_b,
                        node_name=req.target_node,
                        sample_count=total_samples,
                        t_a_mean_ms=round(t_a, 2),
                        t_a_median_ms=round(statistics.fmean(a_meds), 2),
                        t_a_p95_ms=round(statistics.fmean(a_p95s), 2),
                        t_a_std_ms=a_std,
                        throughput_a_rps=round(statistics.fmean(a_rps), 2),
                        t_ab_mean_ms=round(t_ab, 2),
                        t_ab_median_ms=round(statistics.fmean(ab_meds), 2),
                        t_ab_p95_ms=round(statistics.fmean(ab_p95s), 2),
                        t_ab_std_ms=ab_std,
                        throughput_ab_rps=round(statistics.fmean(ab_rps), 2),
                        s_ab=s_ab,
                        s_ba=s_ba,
                        cpu_a_cores=round(cpu_a, 4) if cpu_a is not None else None,
                        cpu_ab_cores=round(cpu_ab, 4) if cpu_ab is not None else None,
                        mem_a_mb=round(mem_a, 2) if mem_a is not None else None,
                        mem_ab_mb=round(mem_ab, 2) if mem_ab is not None else None,
                        throttled_ratio_ab=round(throt_ab, 4) if throt_ab is not None else None,
                        failure_rate_a=round(statistics.fmean(a_fails), 4),
                        failure_rate_ab=round(statistics.fmean(ab_fails), 4),
                        background_cpu_delta=bg_delta,
                    )
                    db.add(rec)

                    # Update EWMA & matrix cell
                    apply_ewma_update(
                        db,
                        EwmaUpdateRequest(
                            target_service=target_a,
                            interferer=interferer_b,
                            observed_s_ab=s_ab,
                            lambda_val=req.lambda_ewma,
                            sample_count=total_samples,
                            failure_rate=rec.failure_rate_ab,
                            unstable_cluster=False,
                        ),
                        offline_s_ab=s_ab,
                        std_dev=ab_std,
                    )

                    # Also record Performance-Resource operating point if CPU cores measured
                    if cpu_a is not None and cpu_a > 0:
                        db.add(
                            PerformanceResourceSampleRecord(
                                service=target_a,
                                cpu_cores=round(cpu_a, 4),
                                request_rate_rps=rec.throughput_a_rps,
                                throughput_rps=rec.throughput_a_rps,
                                mean_latency_ms=rec.t_a_mean_ms,
                                p95_latency_ms=rec.t_a_p95_ms,
                                error_rate=rec.failure_rate_a,
                                source="experiment_isolated",
                            )
                        )

                exp.pairs_completed = idx + 1
                db.commit()

                if req.cooldown_sec > 0 and idx < len(pairs) - 1 and not stop_event.is_set():
                    time.sleep(req.cooldown_sec)

            exp.status = "stopped" if stop_event.is_set() else "completed"
            exp.ended_at = datetime.now(UTC)
            db.commit()
        except Exception as exc:
            logger.exception("Profiling experiment failed", extra={"exp_id": exp_id})
            exp.status = "failed"
            exp.error_message = str(exc)
            exp.ended_at = datetime.now(UTC)
            db.commit()


def start_experiment(
    db: Session,
    req: InterferenceExperimentStartRequest,
    *,
    run_sync: bool = False,
    base_url: str = GATEWAY_URL,
) -> InterferenceExperimentRecord:
    """Create and launch a controlled interference profiling experiment."""
    exp_id = f"exp-{uuid.uuid4().hex[:8]}"
    pairs = [(a, b) for a in req.targets for b in req.interferers if a != b]
    record = InterferenceExperimentRecord(
        id=exp_id,
        name=req.name,
        status="running",
        target_node=req.target_node,
        targets_json=json.dumps(req.targets),
        interferers_json=json.dumps(req.interferers),
        repetitions=req.repetitions,
        concurrency=req.concurrency,
        measure_sec=req.measure_sec,
        warmup_sec=req.warmup_sec,
        cooldown_sec=req.cooldown_sec,
        intensity=req.intensity,
        seed=req.seed,
        pairs_completed=0,
        pairs_total=len(pairs),
    )
    db.add(record)
    db.commit()
    record_audit_event(
        db=db,
        event_type="interference_experiment_started",
        source="interference_api",
        message=(
            f"Started profiling experiment '{exp_id}' "
            f"({len(pairs)} pairs on {req.target_node})."
        ),
    )

    stop_ev = threading.Event()
    _STOP_EVENTS[exp_id] = stop_ev
    if run_sync:
        execute_experiment_worker(exp_id, req, stop_ev, base_url=base_url)
        db.refresh(record)
    else:
        t = threading.Thread(
            target=execute_experiment_worker,
            args=(exp_id, req, stop_ev),
            kwargs={"base_url": base_url},
            daemon=True,
        )
        t.start()
    return record


def stop_experiment(db: Session, exp_id: str) -> InterferenceExperimentRecord | None:
    record = db.get(InterferenceExperimentRecord, exp_id)
    if record is None:
        return None
    if exp_id in _STOP_EVENTS:
        _STOP_EVENTS[exp_id].set()
    if record.status == "running":
        record.status = "stopped"
        record.ended_at = datetime.now(UTC)
        db.commit()
    return record
