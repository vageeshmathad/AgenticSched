"""Shared configuration, HTTP client, and service-chain tracing utilities."""

import asyncio
import os
import socket
import time
from typing import Any

import httpx
from app.metrics import DOWNSTREAM_REQUESTS_TOTAL

SERVICE_ROLE = os.getenv("SERVICE_ROLE", "gateway")
NAMESPACE = os.getenv("KUBE_NAMESPACE", "ecommerce")
PORT = int(os.getenv("SERVICE_PORT", "8000"))

_http_client: httpx.AsyncClient | None = None


def service_url(service_name: str, path: str) -> str:
    """Resolve an in-cluster Kubernetes DNS URL or env override."""
    override = os.getenv(f"SVC_URL_{service_name.upper().replace('-', '_')}")
    base = override or f"http://{service_name}.{NAMESPACE}.svc.cluster.local:{PORT}"
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


def get_http_client() -> httpx.AsyncClient:
    """Return a shared async HTTPX client for downstream service calls."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0))
    return _http_client


async def close_http_client() -> None:
    """Close shared HTTPX client cleanly on shutdown."""
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


def pod_identity() -> dict[str, str]:
    """Return current pod hostname and service role."""
    return {
        "service": SERVICE_ROLE,
        "pod": os.getenv("HOSTNAME", socket.gethostname()),
    }


async def simulate_cpu_work(work_ms: float) -> None:
    """Perform light non-blocking or bounded async service work."""
    if work_ms <= 0:
        return
    await asyncio.sleep(work_ms / 1000.0)


async def call_downstream(
    service_name: str,
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Call a downstream microservice and attach hop timing."""
    client = get_http_client()
    url = service_url(service_name, path)
    started = time.perf_counter()
    status_label = "error"
    try:
        resp = await client.request(
            method,
            url,
            json=json_body,
            params=params,
            headers=headers,
        )
        status_label = str(resp.status_code)
        resp.raise_for_status()
        data = resp.json()
    finally:
        DOWNSTREAM_REQUESTS_TOTAL.labels(
            source_service=SERVICE_ROLE,
            target_service=service_name,
            status_code=status_label,
        ).inc()
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    if isinstance(data, dict) and "_hop_ms" not in data:
        data["_hop_ms"] = elapsed_ms
    return data
