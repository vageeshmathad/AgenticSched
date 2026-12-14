"""Unified lightweight FastAPI microservice entrypoint parameterized by SERVICE_ROLE."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.core import SERVICE_ROLE, close_http_client, pod_identity
from app.handlers import build_role_router
from app.metrics import (
    HTTP_IN_FLIGHT,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    SERVICE_CHAIN_DURATION_SECONDS,
    metrics_response,
)
from app.store import state_store
from fastapi import FastAPI, Request
from starlette.responses import Response

_EXCLUDED_PATHS = {"/metrics", "/healthz", "/readyz", "/info"}

_PATH_TO_CHAIN = (
    ("/api/login", ("login", "high")),
    ("/api/browse", ("browse", "normal")),
    ("/api/cart", ("cart", "high")),
    ("/api/checkout", ("checkout", "critical")),
    ("/api/orders", ("order_tracking", "normal")),
    ("/api/background", ("background", "low")),
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_http_client()
    await state_store.close()


app = FastAPI(
    title=f"AgenticSched E-Commerce :: {SERVICE_ROLE}",
    version="0.3.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def prometheus_middleware(request: Request, call_next) -> Response:
    path = request.url.path
    if path in _EXCLUDED_PATHS:
        return await call_next(request)

    req_class = request.headers.get("X-Request-Class") or "internal"
    HTTP_IN_FLIGHT.labels(service=SERVICE_ROLE).inc()
    started = time.perf_counter()
    status_code = "500"
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        elapsed = time.perf_counter() - started
        HTTP_IN_FLIGHT.labels(service=SERVICE_ROLE).dec()
        HTTP_REQUESTS_TOTAL.labels(
            service=SERVICE_ROLE,
            request_class=req_class,
            method=request.method,
            status_code=status_code,
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            service=SERVICE_ROLE,
            request_class=req_class,
        ).observe(elapsed)
        if SERVICE_ROLE == "gateway":
            for prefix, (chain_name, priority) in _PATH_TO_CHAIN:
                if path.startswith(prefix):
                    SERVICE_CHAIN_DURATION_SECONDS.labels(
                        chain=chain_name,
                        priority_class=priority,
                    ).observe(elapsed)
                    break


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", **pod_identity()}


@app.get("/readyz")
def readyz() -> dict[str, str]:
    return {"status": "ready", **pod_identity()}


@app.get("/info")
def info() -> dict[str, str]:
    return pod_identity()


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return metrics_response()


app.include_router(build_role_router(SERVICE_ROLE))
