"""Scenario definitions, request-class weights, and safety bounds for Phase 3 workloads."""

from dataclasses import dataclass
from typing import Literal

ScenarioName = Literal[
    "steady",
    "flash_sale",
    "noisy_neighbour",
    "high_priority_burst",
    "gradual_drift",
]

BackgroundJobType = Literal[
    "cpu_intensive",
    "memory_intensive",
    "io_intensive",
    "network_intensive",
]

MAX_CONCURRENT_USERS = 50
MAX_SPAWN_RATE = 20
MAX_DURATION_SEC = 600


@dataclass(frozen=True)
class ScenarioSpec:
    name: ScenarioName
    title: str
    description: str
    task_weights: dict[str, int]
    default_background_jobs: tuple[BackgroundJobType, ...]


SCENARIOS: dict[ScenarioName, ScenarioSpec] = {
    "steady": ScenarioSpec(
        name="steady",
        title="Steady E-Commerce Traffic",
        description="Constant concurrent user load across standard browsing, cart, checkout, and tracking.",
        task_weights={
            "login": 10,
            "browse": 30,
            "search": 20,
            "cart": 15,
            "checkout": 12,
            "order_tracking": 8,
            "background": 5,
        },
        default_background_jobs=("cpu_intensive", "io_intensive"),
    ),
    "flash_sale": ScenarioSpec(
        name="flash_sale",
        title="Flash Sale Spike",
        description="Baseline warmup followed by a sharp peak surge and sustained high-concurrency checkout wave.",
        task_weights={
            "login": 10,
            "browse": 22,
            "search": 18,
            "cart": 20,
            "checkout": 20,
            "order_tracking": 8,
            "background": 2,
        },
        default_background_jobs=("cpu_intensive",),
    ),
    "noisy_neighbour": ScenarioSpec(
        name="noisy_neighbour",
        title="Noisy Neighbour Interference",
        description="Mixed user journeys paired with elevated CPU, memory, disk I/O, and network background stress.",
        task_weights={
            "login": 8,
            "browse": 20,
            "search": 12,
            "cart": 12,
            "checkout": 13,
            "order_tracking": 5,
            "background": 30,
        },
        default_background_jobs=(
            "cpu_intensive",
            "memory_intensive",
            "io_intensive",
            "network_intensive",
        ),
    ),
    "high_priority_burst": ScenarioSpec(
        name="high_priority_burst",
        title="High-Priority Checkout Burst",
        description="Sudden burst heavily concentrated on checkout, cart authorization, and login critical paths.",
        task_weights={
            "login": 15,
            "browse": 10,
            "search": 5,
            "cart": 25,
            "checkout": 35,
            "order_tracking": 10,
            "background": 0,
        },
        default_background_jobs=(),
    ),
    "gradual_drift": ScenarioSpec(
        name="gradual_drift",
        title="Gradual Workload Drift",
        description="Monotonic concurrency ramp simulating steadily rising daily traffic.",
        task_weights={
            "login": 10,
            "browse": 28,
            "search": 20,
            "cart": 15,
            "checkout": 12,
            "order_tracking": 10,
            "background": 5,
        },
        default_background_jobs=("memory_intensive", "io_intensive"),
    ),
}


def compute_target_users(
    scenario: ScenarioName,
    elapsed_sec: float,
    max_users: int,
    duration_sec: int,
    spawn_rate: int,
) -> tuple[int, float] | None:
    """Return (target_users, spawn_rate) for LoadTestShape.tick, or None to stop."""
    if elapsed_sec >= duration_sec:
        return None

    capped_users = max(1, min(max_users, MAX_CONCURRENT_USERS))
    capped_spawn = float(max(1, min(spawn_rate, MAX_SPAWN_RATE)))
    progress = elapsed_sec / max(1.0, float(duration_sec))

    if scenario == "steady":
        return (capped_users, capped_spawn)

    if scenario == "flash_sale":
        if progress < 0.20:
            return (max(1, round(capped_users * 0.25)), capped_spawn)
        if progress < 0.70:
            return (capped_users, float(MAX_SPAWN_RATE))
        return (max(1, round(capped_users * 0.35)), capped_spawn)

    if scenario == "high_priority_burst":
        if progress < 0.15 or progress > 0.85:
            return (max(1, round(capped_users * 0.30)), capped_spawn)
        return (capped_users, float(MAX_SPAWN_RATE))

    if scenario == "gradual_drift":
        ratio = 0.20 + 0.80 * progress
        return (max(1, round(capped_users * ratio)), capped_spawn)

    # noisy_neighbour
    return (capped_users, capped_spawn)
