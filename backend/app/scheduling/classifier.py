"""Trusted server-side request classification and anti-spoofing guardrails."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.schemas.scheduling import RequestClassLiteral

ROUTE_SPECS: dict[str, dict] = {
    "/api/v1/checkout": {
        "request_class": "checkout",
        "chain_id": "checkout",
        "priority": 100,
        "target_sla_ms": 600,
        "est_cpu": 0.08,
        "queue_name": "q-critical",
    },
    "/api/v1/cart": {
        "request_class": "cart",
        "chain_id": "cart",
        "priority": 75,
        "target_sla_ms": 300,
        "est_cpu": 0.04,
        "queue_name": "q-high",
    },
    "/api/v1/login": {
        "request_class": "login",
        "chain_id": "login",
        "priority": 70,
        "target_sla_ms": 250,
        "est_cpu": 0.04,
        "queue_name": "q-high",
    },
    "/api/v1/search": {
        "request_class": "search",
        "chain_id": "browse",
        "priority": 45,
        "target_sla_ms": 400,
        "est_cpu": 0.05,
        "queue_name": "q-normal",
    },
    "/api/v1/browse": {
        "request_class": "browse",
        "chain_id": "browse",
        "priority": 40,
        "target_sla_ms": 400,
        "est_cpu": 0.04,
        "queue_name": "q-normal",
    },
    "/api/v1/background": {
        "request_class": "background",
        "chain_id": "background",
        "priority": 10,
        "target_sla_ms": 2500,
        "est_cpu": 0.06,
        "queue_name": "q-background",
    },
}


@dataclass(slots=True)
class ClassifiedRequestContext:
    """Validated server-assigned scheduling context."""

    route_path: str
    request_class: RequestClassLiteral
    chain_id: str
    priority: int
    target_sla_ms: int
    est_cpu: float
    queue_name: str
    spoofing_detected: bool
    arrived_at: datetime
    deadline_at: datetime


def classify_request(
    *,
    route_path: str,
    deadline_ms: int | None = None,
    claimed_priority: int | None = None,
    claimed_class: str | None = None,
    header_claimed_priority: str | None = None,
    header_claimed_class: str | None = None,
) -> ClassifiedRequestContext:
    """Classify request strictly from server route table; detect & ignore client spoofing."""
    normalized = route_path.strip().lower().rstrip("/")
    spec = ROUTE_SPECS.get(normalized)
    if spec is None:
        # Match suffix cleanly if prefixed or query-tagged
        for key, val in ROUTE_SPECS.items():
            if normalized.endswith(key.removeprefix("/api/v1")):
                spec = val
                normalized = key
                break
    if spec is None:
        spec = ROUTE_SPECS["/api/v1/browse"]
        normalized = "/api/v1/browse"

    true_class: RequestClassLiteral = spec["request_class"]
    true_prio = int(spec["priority"])
    target_sla = int(spec["target_sla_ms"])

    spoofed = False
    if claimed_priority is not None and int(claimed_priority) > true_prio:
        spoofed = True
    if claimed_class is not None and claimed_class.strip().lower() != true_class:
        spoofed = True
    if header_claimed_priority is not None:
        try:
            if int(header_claimed_priority) > true_prio:
                spoofed = True
        except ValueError:
            spoofed = True
    if header_claimed_class is not None and header_claimed_class.strip().lower() != true_class:
        spoofed = True

    effective_deadline_ms = min(deadline_ms, target_sla * 4) if deadline_ms else target_sla
    now = datetime.now(UTC)

    return ClassifiedRequestContext(
        route_path=normalized,
        request_class=true_class,
        chain_id=spec["chain_id"],
        priority=true_prio,
        target_sla_ms=target_sla,
        est_cpu=float(spec["est_cpu"]),
        queue_name=spec["queue_name"],
        spoofing_detected=spoofed,
        arrived_at=now,
        deadline_at=now + timedelta(milliseconds=effective_deadline_ms),
    )
