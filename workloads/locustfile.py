"""Locust load generator implementing all 5 e-commerce scenarios and 7 journey classes."""

import json
import os
import random
import time
from pathlib import Path
from typing import Any

import gevent
from locust import HttpUser, LoadTestShape, between, events, task
from scenarios import SCENARIOS, ScenarioName, compute_target_users

RUN_ID = os.getenv("WORKLOAD_RUN_ID", "local")
SCENARIO: ScenarioName = os.getenv("WORKLOAD_SCENARIO", "steady")  # type: ignore[assignment]
TARGET_USERS = int(os.getenv("WORKLOAD_USERS", "10"))
SPAWN_RATE = int(os.getenv("WORKLOAD_SPAWN_RATE", "5"))
DURATION_SEC = int(os.getenv("WORKLOAD_DURATION_SEC", "30"))
SEED = int(os.getenv("WORKLOAD_SEED", "42"))
INTENSITY = int(os.getenv("WORKLOAD_BG_INTENSITY", "1"))
STATS_DIR = Path(os.getenv("WORKLOAD_STATS_DIR", "/runs"))
BG_TYPES_RAW = os.getenv("WORKLOAD_BG_JOBS", "")

SPEC = SCENARIOS.get(SCENARIO, SCENARIOS["steady"])
BG_TYPES = [j.strip() for j in BG_TYPES_RAW.split(",") if j.strip()] or list(
    SPEC.default_background_jobs or ("cpu_intensive",)
)

SKUS = ["SKU-101", "SKU-102", "SKU-103", "SKU-104", "SKU-105"]
SEARCH_TERMS = ["keyboard", "monitor", "headset", "charger", "enclosure"]
USERS = [
    ("alice@example.com", "usr-001"),
    ("bob@example.com", "usr-002"),
    ("carol@example.com", "usr-003"),
    ("dave@example.com", "usr-004"),
]


def _pick_task(rng: random.Random) -> str:
    choices = [(k, v) for k, v in SPEC.task_weights.items() if v > 0]
    names = [c[0] for c in choices]
    weights = [c[1] for c in choices]
    return rng.choices(names, weights=weights, k=1)[0]


def _export_snapshot(environment: Any, status: str) -> None:
    STATS_DIR.mkdir(parents=True, exist_ok=True)
    total = environment.stats.total
    per_class: dict[str, dict[str, Any]] = {}
    for (name, _method), entry in environment.stats.entries.items():
        if entry.num_requests == 0:
            continue
        per_class[name] = {
            "requests": entry.num_requests,
            "failures": entry.num_failures,
            "avg_latency_ms": round(entry.avg_response_time, 2),
            "p95_latency_ms": round(entry.get_response_time_percentile(0.95) or 0.0, 2),
            "rps": round(entry.total_rps, 2),
        }

    payload = {
        "run_id": RUN_ID,
        "status": status,
        "scenario": SCENARIO,
        "seed": SEED,
        "active_users": environment.runner.user_count if environment.runner else 0,
        "request_count": total.num_requests,
        "error_count": total.num_failures,
        "failure_rate": round(total.fail_ratio, 4),
        "throughput_rps": round(total.total_rps, 2),
        "avg_latency_ms": round(total.avg_response_time, 2),
        "p95_latency_ms": round(total.get_response_time_percentile(0.95) or 0.0, 2),
        "per_class": per_class,
        "updated_at": time.time(),
    }
    tmp_path = STATS_DIR / "snapshot.json.tmp"
    final_path = STATS_DIR / "snapshot.json"
    tmp_path.write_text(json.dumps(payload), encoding="utf-8")
    tmp_path.replace(final_path)


@events.init.add_listener
def on_locust_init(environment: Any, **_kwargs: Any) -> None:
    if STATS_DIR:
        def _ticker() -> None:
            while environment.runner and environment.runner.state != "stopped":
                _export_snapshot(environment, "running")
                gevent.sleep(1.0)
            _export_snapshot(environment, "completed")

        gevent.spawn(_ticker)


@events.test_stop.add_listener
def on_test_stop(environment: Any, **_kwargs: Any) -> None:
    _export_snapshot(environment, "completed")


class EcommerceUser(HttpUser):
    wait_time = between(0.15, 0.55)
    _counter = 0

    def on_start(self) -> None:
        EcommerceUser._counter += 1
        self.rng = random.Random(SEED + EcommerceUser._counter * 97)
        email, user_id = self.rng.choice(USERS)
        self.email = email
        self.user_id = user_id
        self.token = f"tok-{user_id}"
        self.last_order_id: str | None = None

    def _headers(self, req_class: str, priority: str) -> dict[str, str]:
        return {
            "X-Request-Class": req_class,
            "X-Priority": priority,
            "X-Workload-Scenario": SCENARIO,
            "X-Workload-Run-ID": RUN_ID,
            "X-Workload-Seed": str(SEED),
        }

    @task
    def execute_journey(self) -> None:
        choice = _pick_task(self.rng)

        if choice == "login":
            with self.client.post(
                "/api/login",
                json={"email": self.email, "password": "demo-secret"},
                headers=self._headers("login", "high"),
                name="login",
                catch_response=True,
            ) as resp:
                if resp.status_code == 200:
                    self.token = resp.json().get("token", self.token)
                    resp.success()
                else:
                    resp.failure(f"HTTP {resp.status_code}")

        elif choice == "browse":
            self.client.get(
                "/api/browse",
                params={"q": ""},
                headers=self._headers("browse", "normal"),
                name="browse",
            )

        elif choice == "search":
            q = self.rng.choice(SEARCH_TERMS)
            self.client.get(
                "/api/browse",
                params={"q": q},
                headers=self._headers("search", "normal"),
                name="search",
            )

        elif choice == "cart":
            sku = self.rng.choice(SKUS)
            self.client.post(
                "/api/cart",
                json={"user_id": self.user_id, "sku": sku, "qty": 1, "token": self.token},
                headers=self._headers("cart", "high"),
                name="cart",
            )

        elif choice == "checkout":
            with self.client.post(
                "/api/checkout",
                json={
                    "user_id": self.user_id,
                    "payment_method": "simulated_card",
                    "shipping_tier": self.rng.choice(["express", "standard"]),
                },
                headers=self._headers("checkout", "critical"),
                name="checkout",
                catch_response=True,
            ) as resp:
                if resp.status_code == 200:
                    order = resp.json().get("order", {})
                    if order.get("order_id"):
                        self.last_order_id = order["order_id"]
                    resp.success()
                else:
                    resp.failure(f"HTTP {resp.status_code}")

        elif choice == "order_tracking":
            if self.last_order_id:
                self.client.get(
                    f"/api/orders/{self.last_order_id}",
                    headers=self._headers("order_tracking", "normal"),
                    name="order_tracking",
                )
            else:
                self.client.get(
                    f"/api/orders/user/{self.user_id}",
                    headers=self._headers("order_tracking", "normal"),
                    name="order_tracking",
                )

        elif choice == "background":
            job_type = self.rng.choice(BG_TYPES)
            self.client.post(
                "/api/background/run",
                json={"job_type": job_type, "batch_size": 25, "intensity": INTENSITY},
                headers=self._headers("background", "low"),
                name=f"background:{job_type}",
            )


class ScenarioShape(LoadTestShape):
    def tick(self) -> tuple[int, float] | None:
        return compute_target_users(
            scenario=SCENARIO,
            elapsed_sec=self.get_run_time(),
            max_users=TARGET_USERS,
            duration_sec=DURATION_SEC,
            spawn_rate=SPAWN_RATE,
        )
