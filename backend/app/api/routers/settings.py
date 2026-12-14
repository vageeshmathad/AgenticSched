"""Platform settings CRUD endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import PlatformSettingsPayload
from app.services.settings_service import get_platform_settings, update_platform_settings

router = APIRouter(prefix="/settings", tags=["Settings"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=PlatformSettingsPayload, summary="Get platform settings")
def read_settings(db: DbSession) -> PlatformSettingsPayload:
    return get_platform_settings(db)


@router.put("", response_model=PlatformSettingsPayload, summary="Update platform settings")
def save_settings(
    payload: PlatformSettingsPayload,
    db: DbSession,
) -> PlatformSettingsPayload:
    return update_platform_settings(db, payload)
