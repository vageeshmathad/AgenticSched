"""Low-level Prometheus HTTP API client with connection pooling and safe NaN handling."""

import math
from datetime import datetime
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.monitoring.prometheus")


def safe_float(value: Any) -> float | None:
    """Convert Prometheus string value to finite float, returning None for NaN/Inf."""
    try:
        num = float(value)
        if math.isfinite(num):
            return num
        return None
    except (TypeError, ValueError):
        return None


class PrometheusClient:
    """Typed wrapper over Prometheus HTTP v1 query and targets endpoints."""

    def __init__(self, base_url: str | None = None, timeout_sec: float = 8.0) -> None:
        self.base_url = (base_url or get_settings().prometheus_url).rstrip("/")
        self.timeout_sec = timeout_sec
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout_sec)

    def is_ready(self) -> bool:
        try:
            resp = self._client.get("/-/ready", timeout=2.5)
            return resp.status_code == 200
        except Exception:
            return False

    def get_targets(self) -> list[dict[str, Any]]:
        resp = self._client.get("/api/v1/targets")
        resp.raise_for_status()
        payload = resp.json()
        return list(payload.get("data", {}).get("activeTargets", []))

    def instant_query(self, promql: str) -> list[dict[str, Any]]:
        try:
            resp = self._client.get("/api/v1/query", params={"query": promql})
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("PromQL instant query error", extra={"query": promql, "error": str(exc)})
            return []
        if payload.get("status") != "success":
            logger.warning("PromQL instant query failed", extra={"query": promql})
            return []
        return list(payload.get("data", {}).get("result", []))

    def range_query(
        self,
        promql: str,
        start: datetime,
        end: datetime,
        step: str = "15s",
    ) -> list[dict[str, Any]]:
        try:
            resp = self._client.get(
                "/api/v1/query_range",
                params={
                    "query": promql,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "step": step,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("PromQL range query error", extra={"query": promql, "error": str(exc)})
            return []
        if payload.get("status") != "success":
            return []
        return list(payload.get("data", {}).get("result", []))
