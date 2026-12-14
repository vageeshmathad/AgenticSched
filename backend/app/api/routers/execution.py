"""Typed FastAPI router for Phase 10 Controlled Kubernetes Execution Engine."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedActor, require_reviewer_actor
from app.core.database import get_db
from app.execution.k8s_client import default_k8s_client
from app.execution.service import (
    cancel_execution_plan,
    create_execution_plan,
    execute_approved_plan,
    get_execution_overview,
    get_execution_policy,
    propose_rollback,
    revalidate_plan,
    review_and_execute_rollback,
    review_execution_plan,
    update_execution_policy,
)
from app.schemas.common import ModuleStatusResponse
from app.schemas.execution import (
    ExecutionAuditOut,
    ExecutionOverviewOut,
    ExecutionPlanCreateIn,
    ExecutionPlanOut,
    ExecutionPolicyConfigOut,
    ExecutionReadinessOut,
    ExecutionReviewIn,
    ExecutionRollbackOut,
    ExecutionRunOut,
    ExecutionStartIn,
    RollbackProposeIn,
)

DbSession = Annotated[Session, Depends(get_db)]
OperatorActor = Annotated[AuthenticatedActor, Depends(require_reviewer_actor)]

router = APIRouter(prefix="/execution", tags=["Kubernetes Execution Engine"])


@router.get("/status", response_model=ModuleStatusResponse)
def get_execution_module_status(db: DbSession) -> ModuleStatusResponse:
    ov = get_execution_overview(db)
    r = ov.readiness
    return ModuleStatusResponse(
        module="execution",
        title="Controlled Kubernetes Execution Engine",
        target_phase=10,
        status="active" if r.kubernetes_reachable else "degraded",
        data_provenance=r.provenance,
        message=(
            f"Execution controller {r.controller_status} "
            f"(pending={r.pending_approvals}, succeeded={r.succeeded_executions})."
        ),
        planned_capabilities=[
            "Allowlisted Deployment replica scaling & rollout verification",
            "16-point pre-execution validation & SHA-256 plan integrity hashing",
            "JWT HS256 RBAC approval & audited rollback",
        ],
        items=[],
    )


@router.get("/readiness", response_model=ExecutionReadinessOut)
def execution_readiness(db: DbSession) -> ExecutionReadinessOut:
    return get_execution_overview(db).readiness


@router.get("/overview", response_model=ExecutionOverviewOut)
def execution_overview(db: DbSession) -> ExecutionOverviewOut:
    return get_execution_overview(db)


@router.get("/policies", response_model=ExecutionPolicyConfigOut)
def read_execution_policies(db: DbSession) -> ExecutionPolicyConfigOut:
    return get_execution_policy(db)


@router.put("/policies", response_model=ExecutionPolicyConfigOut)
def write_execution_policies(
    payload: ExecutionPolicyConfigOut, db: DbSession, actor: OperatorActor
) -> ExecutionPolicyConfigOut:
    return update_execution_policy(db, payload, actor)


@router.post("/plans", response_model=ExecutionPlanOut)
def create_plan(
    payload: ExecutionPlanCreateIn, db: DbSession, actor: OperatorActor
) -> ExecutionPlanOut:
    return create_execution_plan(db, payload, actor)


@router.post("/plans/{plan_id}/validate", response_model=ExecutionPlanOut)
def validate_plan(plan_id: str, db: DbSession, actor: OperatorActor) -> ExecutionPlanOut:
    return revalidate_plan(db, plan_id, actor)


@router.post("/plans/{plan_id}/approve", response_model=ExecutionPlanOut)
def approve_plan(
    plan_id: str, payload: ExecutionReviewIn, db: DbSession, actor: OperatorActor
) -> ExecutionPlanOut:
    return review_execution_plan(db, plan_id, "approve", payload, actor)


@router.post("/plans/{plan_id}/reject", response_model=ExecutionPlanOut)
def reject_plan(
    plan_id: str, payload: ExecutionReviewIn, db: DbSession, actor: OperatorActor
) -> ExecutionPlanOut:
    return review_execution_plan(db, plan_id, "reject", payload, actor)


@router.post("/plans/{plan_id}/cancel", response_model=ExecutionPlanOut)
def cancel_plan(plan_id: str, db: DbSession, actor: OperatorActor) -> ExecutionPlanOut:
    return cancel_execution_plan(db, plan_id, actor)


@router.post("/plans/{plan_id}/execute", response_model=ExecutionRunOut)
def execute_plan(
    plan_id: str, payload: ExecutionStartIn, db: DbSession, actor: OperatorActor
) -> ExecutionRunOut:
    return execute_approved_plan(db, plan_id, payload, actor)


@router.get("/rollout/{namespace}/{deployment}")
def inspect_rollout(namespace: str, deployment: str, db: DbSession) -> dict:
    policy = get_execution_policy(db)
    if namespace not in policy.allowed_namespaces or deployment not in policy.allowed_deployments:
        return {"allowed": False, "error": "Target not in execution allowlist."}
    st = default_k8s_client.get_deployment_state(namespace, deployment)
    hist = default_k8s_client.get_rollout_history(namespace, deployment)
    return {
        "allowed": True,
        "state": {
            "desired_replicas": st.desired_replicas,
            "available_replicas": st.available_replicas,
            "ready_replicas": st.ready_replicas,
            "generation": st.generation,
            "observed_generation": st.observed_generation,
            "revision": st.revision,
            "pod_restarts": st.pod_restarts,
        },
        "history": [
            {
                "revision": h.revision,
                "replicaset_name": h.replicaset_name,
                "replicas": h.replicas,
                "ready_replicas": h.ready_replicas,
            }
            for h in hist
        ],
    }


@router.post("/runs/{run_id}/rollback", response_model=ExecutionRollbackOut)
def request_rollback(
    run_id: str, payload: RollbackProposeIn, db: DbSession, actor: OperatorActor
) -> ExecutionRollbackOut:
    return propose_rollback(db, run_id, payload, actor)


@router.post("/rollbacks/{rollback_id}/{action}", response_model=ExecutionRollbackOut)
def decide_rollback(
    rollback_id: str,
    action: str,
    payload: ExecutionReviewIn,
    db: DbSession,
    actor: OperatorActor,
) -> ExecutionRollbackOut:
    return review_and_execute_rollback(db, rollback_id, action, payload, actor)


@router.get("/audits", response_model=list[ExecutionAuditOut])
def list_audits(db: DbSession) -> list[ExecutionAuditOut]:
    return get_execution_overview(db).audits
