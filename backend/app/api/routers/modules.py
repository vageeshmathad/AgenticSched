"""Modular status contracts for Phase 3-11 engines pending activation."""

from fastapi import APIRouter

from app.schemas.common import DataProvenance, ModuleStatusResponse

router = APIRouter(tags=["Phase Engines"])


def _pending_module(
    module: str,
    title: str,
    target_phase: int,
    message: str,
    capabilities: list[str],
) -> ModuleStatusResponse:
    return ModuleStatusResponse(
        module=module,
        title=title,
        target_phase=target_phase,
        status="pending_phase",
        data_provenance=DataProvenance.UNAVAILABLE,
        message=message,
        planned_capabilities=capabilities,
        items=[],
    )


# All Phase 0-11 modules are now served by dedicated routers.
