"""Workload orchestration service managing containerized Locust runs and SQLite persistence."""

import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError, ValidationDomainError
from app.core.logging import get_logger
from app.models.workload import WorkloadRunRecord
from app.schemas.common import DataProvenance
from app.schemas.workload import (
    WorkloadClassMetric,
    WorkloadLimits,
    WorkloadOverviewResponse,
    WorkloadRunOut,
    WorkloadScenarioInfo,
    WorkloadStartRequest,
)
from app.services.system_service import record_audit_event

logger = get_logger("app.services.workload")

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKLOADS_DIR = REPO_ROOT / "workloads"
RUNS_DIR = WORKLOADS_DIR / "runs"

if str(WORKLOADS_DIR) not in sys.path:
    sys.path.insert(0, str(WORKLOADS_DIR))

from scenarios import (  # noqa: E402
    MAX_CONCURRENT_USERS,
    MAX_DURATION_SEC,
    MAX_SPAWN_RATE,
    SCENARIOS,
)

LOCUST_IMAGE = "agenticsched/locust-runner:0.1.0"


class WorkloadRunner(Protocol):
    """Abstraction over Locust execution backend for clean testing."""

    def start(self, run: WorkloadRunRecord, run_dir: Path) -> str: ...
    def is_running(self, container_name: str) -> bool: ...
    def stop(self, container_name: str) -> None: ...


class DockerLocustRunner:
    """Runs Locust inside the Linux agenticsched/locust-runner container."""

    def _docker_target(self, target_url: str) -> str:
        return (
            target_url.replace("http://127.0.0.1", "http://host.docker.internal")
            .replace("http://localhost", "http://host.docker.internal")
            .rstrip("/")
        )

    def start(self, run: WorkloadRunRecord, run_dir: Path) -> str:
        run_dir.mkdir(parents=True, exist_ok=True)
        container_name = f"locust-run-{run.id}"
        bg_jobs = ",".join(json.loads(run.background_jobs_json))
        docker_target = self._docker_target(run.target_url)

        cmd = [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container_name,
            "--add-host=host.docker.internal:host-gateway",
            "-v",
            f"{run_dir.resolve()}:/runs",
            "-e",
            f"WORKLOAD_RUN_ID={run.id}",
            "-e",
            f"WORKLOAD_SCENARIO={run.scenario}",
            "-e",
            f"WORKLOAD_USERS={run.concurrent_users}",
            "-e",
            f"WORKLOAD_SPAWN_RATE={run.spawn_rate}",
            "-e",
            f"WORKLOAD_DURATION_SEC={run.duration_sec}",
            "-e",
            f"WORKLOAD_SEED={run.seed}",
            "-e",
            f"WORKLOAD_BG_JOBS={bg_jobs}",
            "-e",
            f"WORKLOAD_BG_INTENSITY={run.background_intensity}",
            "-e",
            "WORKLOAD_STATS_DIR=/runs",
            LOCUST_IMAGE,
            "-H",
            docker_target,
            "--csv=/runs/locust",
            "--exit-code-on-error",
            "0",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip() or "Failed to start Locust container."
            raise AppError(
                message=f"Could not launch Locust container: {err}",
                code="workload_launch_failed",
                status_code=503,
            )
        return container_name

    def is_running(self, container_name: str) -> bool:
        proc = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip().lower() == "true"

    def stop(self, container_name: str) -> None:
        subprocess.run(
            ["docker", "stop", "-t", "2", container_name],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )


_runner: WorkloadRunner = DockerLocustRunner()


def get_runner() -> WorkloadRunner:
    return _runner


def set_runner(runner: WorkloadRunner) -> None:
    global _runner
    _runner = runner


def list_scenarios() -> list[WorkloadScenarioInfo]:
    return [
        WorkloadScenarioInfo(
            name=spec.name,
            title=spec.title,
            description=spec.description,
            task_weights=spec.task_weights,
            default_background_jobs=list(spec.default_background_jobs),
        )
        for spec in SCENARIOS.values()
    ]


def _to_schema(record: WorkloadRunRecord) -> WorkloadRunOut:
    raw_classes: dict[str, Any] = json.loads(record.per_class_json or "{}")
    per_class = {
        k: WorkloadClassMetric.model_validate(v)
        for k, v in raw_classes.items()
    }
    return WorkloadRunOut(
        id=record.id,
        scenario=record.scenario,  # type: ignore[arg-type]
        status=record.status,  # type: ignore[arg-type]
        target_url=record.target_url,
        concurrent_users=record.concurrent_users,
        spawn_rate=record.spawn_rate,
        duration_sec=record.duration_sec,
        seed=record.seed,
        background_jobs=json.loads(record.background_jobs_json or "[]"),
        background_intensity=record.background_intensity,
        active_users=record.active_users,
        request_count=record.request_count,
        error_count=record.error_count,
        failure_rate=record.failure_rate,
        throughput_rps=record.throughput_rps,
        avg_latency_ms=record.avg_latency_ms,
        p95_latency_ms=record.p95_latency_ms,
        per_class=per_class,
        error_message=record.error_message,
        started_at=record.started_at,
        ended_at=record.ended_at,
    )


def _sync_run_snapshot(db: Session, record: WorkloadRunRecord) -> WorkloadRunRecord:
    if record.status != "running":
        return record

    snapshot_file = RUNS_DIR / record.id / "snapshot.json"
    if snapshot_file.exists():
        try:
            snap = json.loads(snapshot_file.read_text(encoding="utf-8"))
            record.active_users = int(snap.get("active_users", record.active_users))
            record.request_count = int(snap.get("request_count", record.request_count))
            record.error_count = int(snap.get("error_count", record.error_count))
            record.failure_rate = float(snap.get("failure_rate", record.failure_rate))
            record.throughput_rps = float(snap.get("throughput_rps", record.throughput_rps))
            record.avg_latency_ms = float(snap.get("avg_latency_ms", record.avg_latency_ms))
            record.p95_latency_ms = float(snap.get("p95_latency_ms", record.p95_latency_ms))
            record.per_class_json = json.dumps(snap.get("per_class", {}))
            if snap.get("status") == "completed":
                record.status = "completed"
                record.active_users = 0
                record.ended_at = record.ended_at or datetime.now(UTC)
        except Exception as exc:
            logger.warning("Failed reading workload snapshot", extra={"error": str(exc)})

    if record.status == "running" and record.container_name:
        if not get_runner().is_running(record.container_name):
            record.status = "completed"
            record.active_users = 0
            record.ended_at = record.ended_at or datetime.now(UTC)

    db.commit()
    return record


def start_workload(db: Session, req: WorkloadStartRequest) -> WorkloadRunOut:
    """Validate concurrency bounds, launch Locust, and persist run record."""
    if not req.target_url.startswith(("http://", "https://")):
        raise ValidationDomainError("target_url must start with http:// or https://")

    existing = db.scalars(
        select(WorkloadRunRecord).where(WorkloadRunRecord.status == "running")
    ).all()
    for active in existing:
        _sync_run_snapshot(db, active)
        if active.status == "running":
            raise ValidationDomainError(
                message=(
                    f"Workload run '{active.id}' is already active. "
                    "Stop the current run before starting another."
                )
            )

    run_id = f"wl-{uuid.uuid4().hex[:8]}"
    spec = SCENARIOS[req.scenario]
    bg_jobs = req.background_jobs or list(spec.default_background_jobs)

    record = WorkloadRunRecord(
        id=run_id,
        scenario=req.scenario,
        status="running",
        target_url=req.target_url.rstrip("/"),
        concurrent_users=req.concurrent_users,
        spawn_rate=req.spawn_rate,
        duration_sec=req.duration_sec,
        seed=req.seed,
        background_jobs_json=json.dumps(bg_jobs),
        background_intensity=req.background_intensity,
    )
    run_dir = RUNS_DIR / run_id
    try:
        container_name = get_runner().start(record, run_dir)
        record.container_name = container_name
    except Exception:
        record.status = "failed"
        record.ended_at = datetime.now(UTC)
        raise

    db.add(record)
    db.commit()
    record_audit_event(
        db=db,
        event_type="workload_started",
        source="workloads_api",
        message=(
            f"Started workload '{run_id}' (scenario={req.scenario}, "
            f"users={req.concurrent_users}, duration={req.duration_sec}s, seed={req.seed})."
        ),
    )
    return _to_schema(record)


def stop_workload(db: Session, run_id: str) -> WorkloadRunOut:
    """Stop an active workload run and persist final stats."""
    record = db.get(WorkloadRunRecord, run_id)
    if record is None:
        raise NotFoundError(f"Workload run '{run_id}' not found.")

    if record.status == "running" and record.container_name:
        get_runner().stop(record.container_name)
        _sync_run_snapshot(db, record)
        record.status = "stopped"
        record.active_users = 0
        record.ended_at = datetime.now(UTC)
        db.commit()
        record_audit_event(
            db=db,
            event_type="workload_stopped",
            source="workloads_api",
            message=f"Stopped workload '{run_id}' after {record.request_count} requests.",
        )
    return _to_schema(record)


def get_workload_run(db: Session, run_id: str) -> WorkloadRunOut:
    record = db.get(WorkloadRunRecord, run_id)
    if record is None:
        raise NotFoundError(f"Workload run '{run_id}' not found.")
    _sync_run_snapshot(db, record)
    return _to_schema(record)


def get_workload_overview(db: Session, limit: int = 20) -> WorkloadOverviewResponse:
    rows = db.scalars(
        select(WorkloadRunRecord).order_by(desc(WorkloadRunRecord.started_at)).limit(limit)
    ).all()
    synced = [_sync_run_snapshot(db, row) for row in rows]
    runs_out = [_to_schema(r) for r in synced]
    active = next((r for r in runs_out if r.status == "running"), None)

    return WorkloadOverviewResponse(
        active_run=active,
        history=runs_out,
        scenarios=list_scenarios(),
        limits=WorkloadLimits(
            max_concurrent_users=MAX_CONCURRENT_USERS,
            max_spawn_rate=MAX_SPAWN_RATE,
            max_duration_sec=MAX_DURATION_SEC,
        ),
        provenance=DataProvenance.SYNTHETIC,
    )
