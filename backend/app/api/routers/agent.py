"""Typed FastAPI router for Phase 8 Agentic AI Supervisor."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.agent.policies import list_policies
from app.agent.supervisor import (
    cancel_decision,
    get_agent_overview,
    get_decision_detail,
    review_recommendation,
    run_decision_cycle,
)
from app.core.database import get_db
from app.schemas.agent import (
    AgentActivityItemOut,
    AgentDecisionDetailOut,
    AgentDecisionRunRequest,
    AgentOverviewOut,
    AgentPolicyOut,
    AgentRecommendationOut,
    AgentReviewRequest,
    SituationAssessmentOut,
    ToolCallOut,
)
from app.schemas.common import ModuleStatusResponse

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/agent", tags=["Agentic AI Supervisor"])


@router.get("/status", response_model=ModuleStatusResponse)
def get_agent_module_status(db: DbSession) -> ModuleStatusResponse:
    ov = get_agent_overview(db)
    sup = ov.supervisor
    return ModuleStatusResponse(
        module="agent",
        title="Agentic AI Supervisor",
        target_phase=8,
        status="active",
        data_provenance=ov.current_assessment.data_provenance,
        message=sup.message,
        planned_capabilities=[
            "Typed observation, deterministic situation & evidence assessment",
            "11 whitelisted read/optimize tools + LLM optional advisory & deterministic fallback",
            "11-point hard guardrail validator and human-in-the-loop review (proposal-only)",
        ],
        items=[],
    )


@router.get("/overview", response_model=AgentOverviewOut)
def agent_overview(db: DbSession) -> AgentOverviewOut:
    return get_agent_overview(db)


@router.get("/assessment", response_model=SituationAssessmentOut)
def agent_current_assessment(db: DbSession) -> SituationAssessmentOut:
    return get_agent_overview(db).current_assessment


@router.post("/decisions/run", response_model=AgentDecisionDetailOut)
def trigger_agent_decision(
    payload: AgentDecisionRunRequest,
    db: DbSession,
) -> AgentDecisionDetailOut:
    # Sync def runs in FastAPI worker threadpool so the event loop stays non-blocking.
    return run_decision_cycle(db, payload)


@router.get("/decisions", response_model=list[AgentDecisionDetailOut])
def agent_decisions_history(db: DbSession) -> list[AgentDecisionDetailOut]:
    return get_agent_overview(db).decision_history


@router.get("/decisions/{decision_id}", response_model=AgentDecisionDetailOut)
def agent_decision_detail(decision_id: str, db: DbSession) -> AgentDecisionDetailOut:
    return get_decision_detail(db, decision_id)


@router.post("/decisions/{decision_id}/cancel", response_model=AgentDecisionDetailOut)
def agent_decision_cancel(decision_id: str, db: DbSession) -> AgentDecisionDetailOut:
    return cancel_decision(db, decision_id)


@router.get("/decisions/{decision_id}/tools", response_model=list[ToolCallOut])
def agent_decision_tools(decision_id: str, db: DbSession) -> list[ToolCallOut]:
    return get_decision_detail(db, decision_id).tool_calls


@router.get("/recommendations", response_model=list[AgentRecommendationOut])
def agent_recommendations(db: DbSession) -> list[AgentRecommendationOut]:
    return get_agent_overview(db).recommendations


@router.post("/recommendations/{recommendation_id}/approve", response_model=AgentRecommendationOut)
def approve_agent_recommendation(
    recommendation_id: str,
    payload: AgentReviewRequest,
    db: DbSession,
    x_actor_role: Annotated[str, Header()] = "viewer",
    x_actor_id: Annotated[str, Header()] = "anonymous",
) -> AgentRecommendationOut:
    return review_recommendation(
        db,
        recommendation_id=recommendation_id,
        action="approved",
        reviewer_id=x_actor_id,
        reviewer_role=x_actor_role,
        payload=payload,
    )


@router.post("/recommendations/{recommendation_id}/reject", response_model=AgentRecommendationOut)
def reject_agent_recommendation(
    recommendation_id: str,
    payload: AgentReviewRequest,
    db: DbSession,
    x_actor_role: Annotated[str, Header()] = "viewer",
    x_actor_id: Annotated[str, Header()] = "anonymous",
) -> AgentRecommendationOut:
    return review_recommendation(
        db,
        recommendation_id=recommendation_id,
        action="rejected",
        reviewer_id=x_actor_id,
        reviewer_role=x_actor_role,
        payload=payload,
    )


@router.get("/policies", response_model=list[AgentPolicyOut])
def agent_policies(db: DbSession) -> list[AgentPolicyOut]:
    return list_policies(db)


@router.get("/activity", response_model=list[AgentActivityItemOut])
def agent_activity(
    db: DbSession,
    limit: int = Query(default=30, ge=1, le=100),
) -> list[AgentActivityItemOut]:
    return get_agent_overview(db).activity_timeline[:limit]
