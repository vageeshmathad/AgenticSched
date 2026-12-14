"""Kubernetes cluster overview and live probe endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import ClusterOverviewResponse
from app.services.cluster_service import probe_cluster
from app.services.system_service import record_audit_event

router = APIRouter(prefix="/cluster", tags=["Cluster"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("/overview", response_model=ClusterOverviewResponse, summary="Cluster state overview")
def read_cluster_overview() -> ClusterOverviewResponse:
    return probe_cluster()


@router.post("/probe", response_model=ClusterOverviewResponse, summary="Trigger cluster probe")
def trigger_cluster_probe(db: DbSession) -> ClusterOverviewResponse:
    result = probe_cluster(force=True)
    record_audit_event(
        db=db,
        event_type="cluster_probe",
        source="cluster_api",
        severity="info" if result.reachable else "warning",
        message=result.message,
    )
    return result
