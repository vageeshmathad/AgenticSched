"""Microservice registry and service-chain topology endpoints."""

from fastapi import APIRouter

from app.schemas.common import ServiceChainBlueprint, ServiceRegistryResponse
from app.services.service_catalog import SERVICE_CHAIN_BLUEPRINTS, get_service_registry

router = APIRouter(prefix="/services", tags=["Services"])


@router.get("/registry", response_model=ServiceRegistryResponse, summary="Service registry")
def read_service_registry() -> ServiceRegistryResponse:
    return get_service_registry()


@router.get(
    "/chains",
    response_model=list[ServiceChainBlueprint],
    summary="Service-chain topology blueprints",
)
def read_service_chains() -> list[ServiceChainBlueprint]:
    return SERVICE_CHAIN_BLUEPRINTS
