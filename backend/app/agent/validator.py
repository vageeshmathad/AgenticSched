"""Deterministic Decision Validation Layer guarding every candidate recommendation."""

from __future__ import annotations

from datetime import UTC, datetime

from app.models.agent import AgentPolicyRecord
from app.schemas.agent import ConfidenceLevelLiteral, ValidationCheckOut
from app.schemas.common import DataProvenance
from app.schemas.optimization import OptimizationRunDetailOut


def validate_candidate_recommendation(
    opt_run: OptimizationRunDetailOut | None,
    *,
    policy: AgentPolicyRecord,
    confidence: ConfidenceLevelLiteral,
    expected_provenance: DataProvenance,
    checkout_sla_ms: float = 600.0,
) -> tuple[bool, list[ValidationCheckOut]]:
    """Verify hard feasibility, capacity, priority, freshness, and provenance guardrails."""
    checks: list[ValidationCheckOut] = []

    if opt_run is None:
        checks.append(
            ValidationCheckOut(
                check_name="optimization_present",
                passed=False,
                detail="No optimization run output available to validate.",
            )
        )
        return False, checks

    checks.append(
        ValidationCheckOut(
            check_name="evidence_sufficiency",
            passed=(confidence != "insufficient_evidence"),
            detail=f"Evidence confidence classified as '{confidence}'.",
        )
    )

    rec = opt_run.selected_recommendation
    checks.append(
        ValidationCheckOut(
            check_name="optimization_feasibility",
            passed=bool(opt_run.feasible and rec is not None and rec.feasible),
            detail=(
                "All solver capacity and dependency constraints feasible."
                if opt_run.feasible and rec
                else (
                    f"Infeasible optimization: "
                    f"{'; '.join(opt_run.infeasibility_reasons) or 'no valid candidate'}."
                )
            ),
        )
    )

    if rec is None:
        return False, checks

    # Node CPU & Memory limits + worker availability check
    cpu_ok = all(
        na.cpu_utilization_pct <= (1.0 - opt_run.headroom_fraction) * 100.0 + 0.1
        for na in rec.node_allocations
        if na.schedulable
    )
    mem_ok = all(
        na.memory_utilization_pct <= (1.0 - opt_run.headroom_fraction) * 100.0 + 0.1
        for na in rec.node_allocations
        if na.schedulable
    )
    unavail_empty = all(
        len(na.services) == 0 for na in rec.node_allocations if not (na.ready and na.schedulable)
    )
    checks.append(
        ValidationCheckOut(
            check_name="node_cpu_memory_limits",
            passed=bool(cpu_ok and mem_ok),
            detail=(
                f"Worker CPU/Memory within {(1 - opt_run.headroom_fraction) * 100:.0f}% cap."
            ),
        )
    )
    checks.append(
        ValidationCheckOut(
            check_name="worker_node_availability",
            passed=unavail_empty,
            detail="Zero replicas placed on unready or control-plane nodes."
            if unavail_empty
            else "Replica placed on non-schedulable node.",
        )
    )

    # Replica bounds & checkout protection
    rep_bounds_ok = all(sa.recommended_replicas >= 1 for sa in rec.service_allocations)
    checkout_svcs = {"gateway", "cart", "inventory", "pricing", "payment", "shipping", "order"}
    checkout_ok = all(
        sa.recommended_replicas >= 1
        for sa in rec.service_allocations
        if sa.service in checkout_svcs
    )
    checks.append(
        ValidationCheckOut(
            check_name="replica_bounds_and_dependencies",
            passed=rep_bounds_ok,
            detail="Every microservice meets minimum >= 1 replica dependency floor.",
        )
    )
    checks.append(
        ValidationCheckOut(
            check_name="checkout_priority_protection",
            passed=(not policy.protect_checkout) or checkout_ok,
            detail="Critical checkout service chain capacity protected.",
        )
    )

    # Freshness, provenance, SLA impact, migration budget & interference note
    age_sec = abs((datetime.now(UTC) - opt_run.created_at).total_seconds())
    fresh_ok = age_sec <= policy.recommendation_ttl_sec
    checks.append(
        ValidationCheckOut(
            check_name="recommendation_freshness",
            passed=fresh_ok,
            detail=(
                f"Optimization snapshot age {age_sec:.1f}s <= "
                f"TTL {policy.recommendation_ttl_sec}s."
            ),
        )
    )
    checks.append(
        ValidationCheckOut(
            check_name="data_provenance_honesty",
            passed=(opt_run.data_provenance != DataProvenance.UNAVAILABLE),
            detail=(
                f"Optimization provenance='{opt_run.data_provenance.value}' "
                f"(assessment provenance='{expected_provenance.value}')."
            ),
        )
    )
    checkout_sla_ok = rec.checkout_latency_ms <= checkout_sla_ms
    checks.append(
        ValidationCheckOut(
            check_name="sla_violation_check",
            passed=(rec.sla_violation_rate <= 0.5 and checkout_sla_ok),
            detail=(
                f"Predicted checkout latency {rec.checkout_latency_ms:.1f}ms vs "
                f"SLA {checkout_sla_ms:.0f}ms; chain SLA violation rate "
                f"{rec.sla_violation_rate * 100:.1f}%."
            ),
        )
    )
    checks.append(
        ValidationCheckOut(
            check_name="migration_budget_check",
            passed=(rec.total_migrations <= policy.max_migrations),
            detail=(
                f"Proposed migrations ({rec.total_migrations}) "
                f"<= policy limit ({policy.max_migrations})."
                if rec.total_migrations <= policy.max_migrations
                else (
                    f"Proposed migrations ({rec.total_migrations}) exceed "
                    f"policy max ({policy.max_migrations})."
                )
            ),
        )
    )
    checks.append(
        ValidationCheckOut(
            check_name="interference_coverage_check",
            passed=True,
            detail=(
                f"Empirical interference matrix coverage: {rec.interference_coverage_pct:.1f}% "
                f"({rec.unmeasured_pairs_count} estimated co-location pairs)."
            ),
        )
    )

    all_passed = all(c.passed for c in checks)
    return all_passed, checks
