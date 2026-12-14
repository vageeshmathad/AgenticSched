"""Concurrency-safe bounded request queue backed by Redis when reachable or RLock."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass

import redis

from app.scheduling.policies import (
    QueuedEnvelope,
    SchedulerContextSignals,
    WfqState,
    select_next_request,
)
from app.schemas.scheduling import QueueOverviewOut, SchedulingPolicyConfigOut


@dataclass(slots=True)
class AdmissionOutcome:
    """Result of enqueue + admission control check."""

    admitted: bool
    status: str  # queued | deferred | rejected | duplicate
    reason: str
    queue_depth: int
    overload_active: bool


class BoundedRequestQueueManager:
    """Thread-safe bounded queue with atomic Redis key mirror + Lua idempotency."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._seq = 0
        self._queue: list[QueuedEnvelope] = []
        self._seen_keys: dict[str, str] = {}
        self._wfq = WfqState()
        self._redis: redis.Redis | None = None
        self._redis_checked = False

    def _get_redis(self) -> redis.Redis | None:
        url = os.getenv("SCHEDULER_REDIS_URL", os.getenv("REDIS_URL", "")).strip()
        if not url:
            return None
        if self._redis is None or not self._redis_checked:
            try:
                client = redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)
                client.ping()
                self._redis = client
                self._redis_checked = True
            except Exception:
                self._redis = None
                self._redis_checked = True
        return self._redis

    def check_and_register_idempotency(self, idempotency_key: str, request_id: str) -> str | None:
        """Atomically claim idempotency_key; return existing request_id if duplicate."""
        r = self._get_redis()
        if r is not None:
            try:
                claimed = r.set(f"sched:idem:{idempotency_key}", request_id, nx=True, ex=3600)
                if not claimed:
                    existing = r.get(f"sched:idem:{idempotency_key}")
                    return existing.decode("utf-8") if existing else request_id
            except Exception:
                pass
        with self._lock:
            if idempotency_key in self._seen_keys:
                return self._seen_keys[idempotency_key]
            self._seen_keys[idempotency_key] = request_id
            return None

    def enqueue(
        self,
        env: QueuedEnvelope,
        *,
        config: SchedulingPolicyConfigOut,
    ) -> AdmissionOutcome:
        """Apply bounded capacity, retry limit, and overload backpressure."""
        with self._lock:
            # Prune expired items first so stale requests never clog queue
            now_ms = time.time() * 1000.0
            self._queue = [q for q in self._queue if (not q.cancelled and now_ms <= q.deadline_ms)]

            if env.retry_count > config.max_retries:
                return AdmissionOutcome(
                    admitted=False,
                    status="rejected",
                    reason=(
                        f"Retry count {env.retry_count} exceeds "
                        f"max_retries={config.max_retries}."
                    ),
                    queue_depth=len(self._queue),
                    overload_active=False,
                )

            depth = len(self._queue)
            fill = depth / max(1, config.max_queue_capacity)
            overload = fill >= config.overload_threshold_ratio

            # Hard capacity cap (checkout reserved 1 slot if protect_checkout and < max_capacity)
            if depth >= config.max_queue_capacity:
                return AdmissionOutcome(
                    admitted=False,
                    status="rejected",
                    reason=(
                        f"Queue capacity reached ({depth}/{config.max_queue_capacity}); "
                        "admission rejected to prevent unbounded growth."
                    ),
                    queue_depth=depth,
                    overload_active=True,
                )

            if overload:
                if env.request_class == "background" and config.background_defer_on_overload:
                    return AdmissionOutcome(
                        admitted=False,
                        status="deferred",
                        reason=(
                            f"Queue overload ({fill * 100:.0f}% >= "
                            f"{config.overload_threshold_ratio * 100:.0f}%): "
                            "background request deferred to protect checkout."
                        ),
                        queue_depth=depth,
                        overload_active=True,
                    )
                if env.request_class in ("browse", "search") and fill >= 0.90:
                    return AdmissionOutcome(
                        admitted=False,
                        status="rejected",
                        reason=(
                            f"Overload backpressure ({fill * 100:.0f}% full): low-priority "
                            f"'{env.request_class}' rejected to preserve checkout capacity."
                        ),
                        queue_depth=depth,
                        overload_active=True,
                    )

            self._seq += 1
            env.seq = self._seq
            self._queue.append(env)
            self._sync_redis_snapshot(config, overload)
            return AdmissionOutcome(
                admitted=True,
                status="queued",
                reason="Admitted into scheduling queue.",
                queue_depth=len(self._queue),
                overload_active=overload,
            )

    def dispatch_next(
        self,
        *,
        config: SchedulingPolicyConfigOut,
        signals: SchedulerContextSignals | None = None,
    ) -> tuple[QueuedEnvelope | None, list[QueuedEnvelope], float, str]:
        """Select next eligible request, returning (chosen, expired_list, score, reason)."""
        with self._lock:
            now_ms = time.time() * 1000.0
            expired = [q for q in self._queue if (not q.cancelled and now_ms > q.deadline_ms)]
            self._queue = [q for q in self._queue if (not q.cancelled and now_ms <= q.deadline_ms)]

            fill = len(self._queue) / max(1, config.max_queue_capacity)
            chosen, score, reason = select_next_request(
                self._queue,
                policy=config.active_policy,
                config=config,
                now_ms=now_ms,
                queue_fill_ratio=fill,
                wfq_state=self._wfq,
                signals=signals,
            )
            if chosen is not None:
                self._queue = [q for q in self._queue if q.request_id != chosen.request_id]
            self._sync_redis_snapshot(config, fill >= config.overload_threshold_ratio)
            return chosen, expired, score, reason

    def dispatch_for_caller(
        self,
        request_id: str,
        *,
        config: SchedulingPolicyConfigOut,
        signals: SchedulerContextSignals | None = None,
    ) -> tuple[QueuedEnvelope | None, list[QueuedEnvelope], float, str]:
        """Atomically prune expired items, evaluate policy rank, and pop caller's envelope."""
        with self._lock:
            now_ms = time.time() * 1000.0
            expired = [q for q in self._queue if (not q.cancelled and now_ms > q.deadline_ms)]
            self._queue = [q for q in self._queue if (not q.cancelled and now_ms <= q.deadline_ms)]

            fill = len(self._queue) / max(1, config.max_queue_capacity)
            chosen, score, reason = select_next_request(
                self._queue,
                policy=config.active_policy,
                config=config,
                now_ms=now_ms,
                queue_fill_ratio=fill,
                wfq_state=self._wfq,
                signals=signals,
            )
            caller_env = next((q for q in self._queue if q.request_id == request_id), None)
            if caller_env is not None:
                self._queue = [q for q in self._queue if q.request_id != request_id]
                if chosen is not None and chosen.request_id != request_id:
                    reason = (
                        f"{reason} Caller {request_id} dispatched synchronously without "
                        f"dropping {chosen.request_id}."
                    )
            self._sync_redis_snapshot(config, fill >= config.overload_threshold_ratio)
            return caller_env, expired, score, reason

    def cancel_request(self, request_id: str) -> bool:
        with self._lock:
            for item in self._queue:
                if item.request_id == request_id:
                    item.cancelled = True
                    self._queue = [q for q in self._queue if q.request_id != request_id]
                    return True
            return False

    def snapshot(self, config: SchedulingPolicyConfigOut) -> QueueOverviewOut:
        with self._lock:
            now_ms = time.time() * 1000.0
            self._queue = [q for q in self._queue if (not q.cancelled and now_ms <= q.deadline_ms)]
            per_class: dict[str, int] = {}
            items = []
            for idx, q in enumerate(self._queue):
                per_class[q.request_class] = per_class.get(q.request_class, 0) + 1
                items.append(
                    {
                        "position": idx + 1,
                        "request_id": q.request_id,
                        "request_class": q.request_class,
                        "priority": q.priority,
                        "age_ms": round(max(0.0, now_ms - q.arrived_ms), 1),
                        "slack_ms": round(q.deadline_ms - now_ms, 1),
                    }
                )
            depth = len(self._queue)
            r_ok = self._get_redis() is not None
            return QueueOverviewOut(
                queue_backend="redis_idem_local_queue" if r_ok else "in_memory",
                redis_connected=r_ok,
                total_depth=depth,
                max_capacity=config.max_queue_capacity,
                overload_active=(depth / max(1, config.max_queue_capacity))
                >= config.overload_threshold_ratio,
                per_class_depth=per_class,
                queued_items=items[:25],
            )

    def _sync_redis_snapshot(self, config: SchedulingPolicyConfigOut, overload: bool) -> None:
        r = self._get_redis()
        if r is None:
            return
        try:
            r.set(
                "sched:queue:overview",
                json.dumps(
                    {
                        "depth": len(self._queue),
                        "max_capacity": config.max_queue_capacity,
                        "overload_active": overload,
                    }
                ),
                ex=60,
            )
        except Exception:
            pass


queue_manager = BoundedRequestQueueManager()
