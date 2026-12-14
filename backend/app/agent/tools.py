"""Strict whitelisted tool registry and prompt-injection sanitizer for Agentic AI."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.forecasting.service import get_latest_class_forecasts
from app.interference.service import get_interference_overview
from app.models.agent import AgentToolCallRecord
from app.monitoring.collector import collect_monitoring_snapshot
from app.optimization.service import execute_optimization_run, get_optimization_run
from app.schemas.agent import ToolCallOut
from app.schemas.optimization import OptimizationRunRequest
from app.services.cluster_service import probe_cluster
from app.services.workload_service import get_workload_overview

_INJECTION_PATTERNS = re.compile(
    r"(ignore previous instructions|disregard above|system prompt|<\|im_start\|>|"
    r"kubectl delete|kubectl scale|rm -rf|drop table)",
    re.IGNORECASE,
)


def sanitize_untrusted_text(raw: str | None) -> str:
    """Neutralize prompt-injection directives inside untrusted telemetry or notes."""
    if not raw:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", raw)
    cleaned = _INJECTION_PATTERNS.sub("[REDACTED_DIRECTIVE]", cleaned)
    return cleaned[:400]


class _StrictToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyToolInput(_StrictToolInput):
    pass


class RunOptToolInput(_StrictToolInput):
    scenario: str = "flash_sale"
    source: str = "auto"
    seed: int = 42
    population_size: int = Field(default=32, ge=12, le=100)
    generations: int = Field(default=20, ge=5, le=80)
    migration_budget: int | None = None


class OptRunIdToolInput(_StrictToolInput):
    run_id: str


TOOL_SCHEMAS: dict[str, type[BaseModel]] = {
    "get_cluster_status": EmptyToolInput,
    "get_node_metrics": EmptyToolInput,
    "get_service_metrics": EmptyToolInput,
    "get_workload_summary": EmptyToolInput,
    "get_service_chain_metrics": EmptyToolInput,
    "get_forecast": EmptyToolInput,
    "get_interference_analysis": EmptyToolInput,
    "run_optimization": RunOptToolInput,
    "get_optimization_result": OptRunIdToolInput,
    "compare_scheduling_candidates": OptRunIdToolInput,
    "validate_recommendation": OptRunIdToolInput,
}


def execute_whitelisted_tool(
    db: Session,
    *,
    decision_id: str,
    step_order: int,
    tool_name: str,
    raw_args: dict[str, Any],
    validator_fn: Callable[[Session, str], dict[str, Any]] | None = None,
) -> ToolCallOut:
    """Validate tool membership + args, execute safely, and persist audit log."""
    started = time.perf_counter()

    if tool_name not in TOOL_SCHEMAS:
        err = f"Tool '{sanitize_untrusted_text(tool_name)}' is not in the Phase 8 allowlist."
        rec = AgentToolCallRecord(
            decision_id=decision_id,
            step_order=step_order,
            tool_name=tool_name[:64],
            input_json=json.dumps(raw_args),
            output_json="{}",
            status="rejected",
            duration_ms=0.0,
            error_message=err,
        )
        db.add(rec)
        db.commit()
        return ToolCallOut(
            step_order=step_order,
            tool_name=tool_name[:64],
            input_payload=raw_args,
            output_payload={},
            status="rejected",
            duration_ms=0.0,
            error_message=err,
            called_at=rec.called_at,
        )

    try:
        parsed = TOOL_SCHEMAS[tool_name].model_validate(raw_args or {})
        out: dict[str, Any]
        if tool_name == "get_cluster_status":
            c = probe_cluster()
            out = {
                "reachable": c.reachable,
                "nodes": [n.model_dump() for n in c.nodes],
                "pod_count": c.pod_count,
                "provenance": c.provenance.value,
            }
        elif tool_name == "get_node_metrics":
            m = collect_monitoring_snapshot(db, window="5m", persist=False)
            out = {
                "prometheus_reachable": m.freshness.prometheus_reachable,
                "freshness_sec": m.freshness.latest_scrape_age_sec,
                "nodes": [n.model_dump() for n in m.nodes],
            }
        elif tool_name == "get_service_metrics":
            m = collect_monitoring_snapshot(db, window="5m", persist=False)
            out = {"services": [s.model_dump() for s in m.services]}
        elif tool_name == "get_workload_summary":
            w = get_workload_overview(db, limit=5)
            out = {
                "active_run_id": w.active_run.id if w.active_run else None,
                "total_runs": len(w.history),
                "recent_scenarios": [r.scenario for r in w.history[:3]],
            }
        elif tool_name == "get_service_chain_metrics":
            m = collect_monitoring_snapshot(db, window="5m", persist=False)
            out = {"chains": [c.model_dump() for c in m.chains]}
        elif tool_name == "get_forecast":
            fc = get_latest_class_forecasts(db)
            out = {
                "classes_ready": len(fc),
                "forecasts": [f.model_dump(mode="json") for f in fc],
            }
        elif tool_name == "get_interference_analysis":
            intf = get_interference_overview(db)
            measured = [
                c
                for c in intf.matrix.cells
                if (c.online_s_ab is not None or c.offline_s_ab is not None)
            ]
            out = {
                "provenance": intf.provenance.value,
                "measured_cells": len(measured),
                "total_cells": len(intf.matrix.cells),
                "max_s_ab": max(
                    [abs(c.online_s_ab or c.offline_s_ab or 0.0) for c in measured],
                    default=None,
                ),
            }
        elif tool_name == "run_optimization":
            assert isinstance(parsed, RunOptToolInput)
            opt_req = OptimizationRunRequest(
                scenario=parsed.scenario,  # type: ignore[arg-type]
                source=parsed.source,  # type: ignore[arg-type]
                algorithm="compare_all",
                population_size=parsed.population_size,
                generations=parsed.generations,
                seed=parsed.seed,
                repeat_seeds=1,
                migration_budget=parsed.migration_budget,
            )
            res = execute_optimization_run(db, opt_req)
            out = {
                "run_id": res.id,
                "feasible": res.feasible,
                "status": res.status,
                "pareto_count": res.pareto_count,
                "data_provenance": res.data_provenance.value,
                "infeasibility_reasons": res.infeasibility_reasons,
            }
        elif tool_name == "get_optimization_result":
            assert isinstance(parsed, OptRunIdToolInput)
            res = get_optimization_run(db, parsed.run_id)
            out = res.model_dump(mode="json")
        elif tool_name == "compare_scheduling_candidates":
            assert isinstance(parsed, OptRunIdToolInput)
            res = get_optimization_run(db, parsed.run_id)
            out = {
                "run_id": res.id,
                "feasible": res.feasible,
                "baselines": [b.model_dump() for b in res.baseline_comparisons],
            }
        else:  # validate_recommendation
            assert isinstance(parsed, OptRunIdToolInput)
            if validator_fn is not None:
                out = validator_fn(db, parsed.run_id)
            else:
                res = get_optimization_run(db, parsed.run_id)
                out = {"run_id": res.id, "feasible": res.feasible}

        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        rec = AgentToolCallRecord(
            decision_id=decision_id,
            step_order=step_order,
            tool_name=tool_name,
            input_json=json.dumps(raw_args),
            output_json=json.dumps(out),
            status="ok",
            duration_ms=elapsed,
        )
        db.add(rec)
        db.commit()
        return ToolCallOut(
            step_order=step_order,
            tool_name=tool_name,
            input_payload=raw_args,
            output_payload=out,
            status="ok",
            duration_ms=elapsed,
            called_at=rec.called_at,
        )
    except Exception as exc:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        err_msg = sanitize_untrusted_text(str(exc))
        rec = AgentToolCallRecord(
            decision_id=decision_id,
            step_order=step_order,
            tool_name=tool_name,
            input_json=json.dumps(raw_args),
            output_json="{}",
            status="error",
            duration_ms=elapsed,
            error_message=err_msg,
        )
        db.add(rec)
        db.commit()
        return ToolCallOut(
            step_order=step_order,
            tool_name=tool_name,
            input_payload=raw_args,
            output_payload={},
            status="error",
            duration_ms=elapsed,
            error_message=err_msg,
            called_at=rec.called_at,
        )
