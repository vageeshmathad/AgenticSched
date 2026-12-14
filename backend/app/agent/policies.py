"""Deterministic scenario policy definitions and persistence helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent import AgentPolicyRecord
from app.schemas.agent import AgentPolicyOut

DEFAULT_POLICIES: list[dict] = [
    {
        "scenario": "steady",
        "cpu_high_pct": 75.0,
        "mem_high_pct": 80.0,
        "latency_sla_ratio": 0.85,
        "intf_high_threshold": 0.25,
        "max_migrations": 4,
        "recommendation_ttl_sec": 900,
        "protect_checkout": True,
        "policy_summary": (
            "Prefer stable placement, avoid unnecessary replica churn, and minimize "
            "migration cost under steady baseline traffic."
        ),
    },
    {
        "scenario": "flash_sale",
        "cpu_high_pct": 65.0,
        "mem_high_pct": 78.0,
        "latency_sla_ratio": 0.70,
        "intf_high_threshold": 0.22,
        "max_migrations": 25,
        "recommendation_ttl_sec": 300,
        "protect_checkout": True,
        "policy_summary": (
            "Examine predicted flash-sale demand, protect checkout capacity, invoke "
            "multi-objective optimization, and verify node headroom before spike saturation."
        ),
    },
    {
        "scenario": "noisy_neighbour",
        "cpu_high_pct": 70.0,
        "mem_high_pct": 78.0,
        "latency_sla_ratio": 0.80,
        "intf_high_threshold": 0.20,
        "max_migrations": 16,
        "recommendation_ttl_sec": 600,
        "protect_checkout": True,
        "policy_summary": (
            "Inspect Phase 5 interference evidence, isolate contended critical chains from "
            "noisy background jobs, and reduce predicted co-location slowdown."
        ),
    },
    {
        "scenario": "high_priority_burst",
        "cpu_high_pct": 68.0,
        "mem_high_pct": 78.0,
        "latency_sla_ratio": 0.72,
        "intf_high_threshold": 0.20,
        "max_migrations": 25,
        "recommendation_ttl_sec": 300,
        "protect_checkout": True,
        "policy_summary": (
            "Prioritize checkout and cart chains, evaluate deferring background-workers, "
            "and preserve minimum service availability across all critical hops."
        ),
    },
    {
        "scenario": "gradual_drift",
        "cpu_high_pct": 72.0,
        "mem_high_pct": 80.0,
        "latency_sla_ratio": 0.80,
        "intf_high_threshold": 0.25,
        "max_migrations": 20,
        "recommendation_ttl_sec": 600,
        "protect_checkout": True,
        "policy_summary": (
            "Evaluate Phase 6 forecast trends for sustained drift pressure rather than single "
            "samples, recommending measured replica adjustments."
        ),
    },
]


def ensure_default_policies(db: Session) -> list[AgentPolicyRecord]:
    """Seed deterministic scenario policies if absent and return all rows."""
    existing = {p.scenario: p for p in db.scalars(select(AgentPolicyRecord)).all()}
    added = False
    for item in DEFAULT_POLICIES:
        if item["scenario"] not in existing:
            rec = AgentPolicyRecord(**item)
            db.add(rec)
            existing[item["scenario"]] = rec
            added = True
    if added:
        db.commit()
    return list(existing.values())


def get_policy_for_scenario(db: Session, scenario: str) -> AgentPolicyRecord:
    ensure_default_policies(db)
    rec = db.get(AgentPolicyRecord, scenario) or db.get(AgentPolicyRecord, "steady")
    assert rec is not None
    return rec


def list_policies(db: Session) -> list[AgentPolicyOut]:
    rows = sorted(ensure_default_policies(db), key=lambda r: r.scenario)
    return [
        AgentPolicyOut(
            scenario=r.scenario,
            cpu_high_pct=r.cpu_high_pct,
            mem_high_pct=r.mem_high_pct,
            latency_sla_ratio=r.latency_sla_ratio,
            intf_high_threshold=r.intf_high_threshold,
            max_migrations=r.max_migrations,
            recommendation_ttl_sec=r.recommendation_ttl_sec,
            protect_checkout=r.protect_checkout,
            policy_summary=r.policy_summary,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
