"""DAG-aware service-chain execution and span tracing (parallel checkout support)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import httpx

from app.schemas.common import DataProvenance
from app.schemas.scheduling import TraceSpanOut

_SERVICE_EXEC_MS: dict[str, float] = {
    "gateway": 2.5,
    "authentication": 5.0,
    "user": 4.0,
    "catalog": 5.5,
    "search": 7.5,
    "recommendation": 6.5,
    "cart": 5.0,
    "inventory": 6.0,
    "pricing": 4.5,
    "payment": 12.0,
    "shipping": 9.5,
    "order": 7.0,
    "notification": 3.5,
    "background-workers": 18.0,
}

_GATEWAY_ENDPOINTS: dict[str, tuple[str, str]] = {
    "login": ("POST", "/api/login"),
    "browse": ("GET", "/api/browse"),
    "search": ("GET", "/api/browse?q=keyboard"),
    "cart": ("GET", "/api/cart/usr-001"),
    "checkout": ("POST", "/api/checkout"),
    "background": ("POST", "/api/background"),
}


@dataclass(slots=True)
class ChainExecutionResult:
    """Measured or simulated DAG service-chain completion & per-hop spans."""

    success: bool
    service_exec_ms: float
    spans: list[TraceSpanOut]
    provenance: DataProvenance
    error_message: str | None = None
    failure_category: str | None = None  # business_validation | timeout | infrastructure | other


def execute_service_chain(
    *,
    request_id: str,
    request_class: str,
    chain_id: str,
    execution_mode: str = "simulated_chain",
    gateway_url: str | None = None,
    load_multiplier: float = 1.0,
    request_payload: dict[str, Any] | None = None,
) -> ChainExecutionResult:
    """Execute request through its DAG respecting sequential and parallel dependencies."""
    if execution_mode == "live_gateway":
        from app.core.config import get_settings

        resolved_gateway = gateway_url or get_settings().gateway_url
        return _execute_live_gateway(
            request_id, request_class, resolved_gateway, request_payload=request_payload
        )

    spans: list[TraceSpanOut] = []
    if chain_id == "checkout":
        # Stage 1: sequential gateway -> cart -> inventory -> pricing
        seq_pre = ["gateway", "cart", "inventory", "pricing"]
        total_ms = 0.0
        for svc in seq_pre:
            d = round(_SERVICE_EXEC_MS[svc] * load_multiplier, 2)
            total_ms += d
            spans.append(TraceSpanOut(stage="upstream", service=svc, duration_ms=d, status="ok"))

        # Stage 2: parallel payment || shipping (cannot proceed to order until both finish)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_pay = pool.submit(lambda: round(_SERVICE_EXEC_MS["payment"] * load_multiplier, 2))
            f_ship = pool.submit(lambda: round(_SERVICE_EXEC_MS["shipping"] * load_multiplier, 2))
            d_pay = f_pay.result()
            d_ship = f_ship.result()

        spans.append(
            TraceSpanOut(
                stage="parallel_settlement",
                service="payment",
                parallel_group="checkout-settlement",
                duration_ms=d_pay,
                status="ok",
            )
        )
        spans.append(
            TraceSpanOut(
                stage="parallel_settlement",
                service="shipping",
                parallel_group="checkout-settlement",
                duration_ms=d_ship,
                status="ok",
            )
        )
        total_ms += max(d_pay, d_ship)

        # Stage 3: sequential order -> notification (runs only after both parallel branches)
        for svc in ["order", "notification"]:
            d = round(_SERVICE_EXEC_MS[svc] * load_multiplier, 2)
            total_ms += d
            spans.append(TraceSpanOut(stage="downstream", service=svc, duration_ms=d, status="ok"))

        return ChainExecutionResult(
            success=True,
            service_exec_ms=round(total_ms, 2),
            spans=spans,
            provenance=DataProvenance.SIMULATED,
        )

    chain_svcs: dict[str, list[str]] = {
        "login": ["gateway", "authentication", "user"],
        "browse": (
            ["gateway", "catalog", "search"]
            if request_class == "search"
            else ["gateway", "catalog", "recommendation"]
        ),
        "cart": ["gateway", "authentication", "cart"],
        "background": ["background-workers"],
    }
    svcs = chain_svcs.get(chain_id, ["gateway", "catalog"])
    total_ms = 0.0
    for idx, svc in enumerate(svcs):
        d = round(_SERVICE_EXEC_MS.get(svc, 5.0) * load_multiplier, 2)
        total_ms += d
        spans.append(
            TraceSpanOut(
                stage="ingress" if idx == 0 else "downstream",
                service=svc,
                duration_ms=d,
                status="ok",
            )
        )
    return ChainExecutionResult(
        success=True,
        service_exec_ms=round(total_ms, 2),
        spans=spans,
        provenance=DataProvenance.SIMULATED,
    )


_LIVE_HTTP_CLIENT = httpx.Client(timeout=8.0)


def _execute_live_gateway(
    request_id: str,
    request_class: str,
    gateway_url: str,
    *,
    request_payload: dict[str, Any] | None = None,
) -> ChainExecutionResult:
    method, path = _GATEWAY_ENDPOINTS.get(request_class, ("GET", "/api/browse"))
    headers = {"X-Request-ID": request_id, "X-Request-Class": request_class}
    payload = None
    if request_class == "login":
        payload = {"email": "alice@example.com", "password": "demo-secret"}
    elif request_class == "checkout":
        uid = (request_payload or {}).get("user_id", "usr-001")
        payload = {
            "user_id": uid,
            "payment_method": "simulated_card",
            "shipping_tier": "express",
        }
    elif request_class == "background":
        payload = {"job_type": "recommendation_retraining", "intensity": 1}

    started = time.perf_counter()
    try:
        url = f"{gateway_url.rstrip('/')}{path}"
        if method == "POST":
            resp = _LIVE_HTTP_CLIENT.post(url, json=payload, headers=headers)
        else:
            resp = _LIVE_HTTP_CLIENT.get(url, headers=headers)
        resp.raise_for_status()
        body = resp.json()
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        gw_trace = body.get("trace") if isinstance(body, dict) else None
        if isinstance(gw_trace, list) and gw_trace:
            # Gateway does not emit per-hop timestamps; label equal-split spans as estimated.
            per_hop = round(elapsed / len(gw_trace), 2)
            spans = [
                TraceSpanOut(
                    stage="live_gateway_estimated_split",
                    service=f"{t.get('step', 'hop')} ({t.get('pod', 'pod')})",
                    parallel_group=(
                        "checkout-settlement"
                        if "parallel" in str(t.get("step", ""))
                        else None
                    ),
                    duration_ms=per_hop,
                    status="ok",
                )
                for t in gw_trace
            ]
        else:
            spans = [
                TraceSpanOut(
                    stage="live_gateway_chain",
                    service=f"gateway->{request_class}",
                    duration_ms=elapsed,
                    status="ok",
                )
            ]
        return ChainExecutionResult(
            success=True,
            service_exec_ms=elapsed,
            spans=spans,
            provenance=DataProvenance.ACTUAL,
        )
    except httpx.TimeoutException as exc:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        return ChainExecutionResult(
            success=False,
            service_exec_ms=elapsed,
            spans=[
                TraceSpanOut(
                    stage="live_gateway_chain",
                    service=f"gateway->{request_class}",
                    duration_ms=elapsed,
                    status="timeout",
                )
            ],
            provenance=DataProvenance.ACTUAL,
            error_message=str(exc),
            failure_category="timeout",
        )
    except httpx.HTTPStatusError as exc:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        code = exc.response.status_code
        cat = "business_validation" if 400 <= code < 500 else "infrastructure"
        return ChainExecutionResult(
            success=False,
            service_exec_ms=elapsed,
            spans=[
                TraceSpanOut(
                    stage="live_gateway_chain",
                    service=f"gateway->{request_class}",
                    duration_ms=elapsed,
                    status="failed",
                )
            ],
            provenance=DataProvenance.ACTUAL,
            error_message=f"HTTP {code}: {exc.response.text[:160]}",
            failure_category=cat,
        )
    except Exception as exc:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        cat = "infrastructure" if isinstance(exc, httpx.RequestError) else "other"
        return ChainExecutionResult(
            success=False,
            service_exec_ms=elapsed,
            spans=[
                TraceSpanOut(
                    stage="live_gateway_chain",
                    service=f"gateway->{request_class}",
                    duration_ms=elapsed,
                    status="failed",
                )
            ],
            provenance=DataProvenance.ACTUAL,
            error_message=str(exc),
            failure_category=cat,
        )
