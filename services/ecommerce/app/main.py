"""Unified lightweight FastAPI microservice entrypoint parameterized by SERVICE_ROLE."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.core import SERVICE_ROLE, close_http_client, pod_identity
from app.handlers import build_role_router
from app.store import state_store
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_http_client()
    await state_store.close()


app = FastAPI(
    title=f"AgenticSched E-Commerce :: {SERVICE_ROLE}",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", **pod_identity()}


@app.get("/readyz")
def readyz() -> dict[str, str]:
    return {"status": "ready", **pod_identity()}


@app.get("/info")
def info() -> dict[str, str]:
    return pod_identity()


app.include_router(build_role_router(SERVICE_ROLE))
