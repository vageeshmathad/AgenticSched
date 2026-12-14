"""Persistent platform settings service backed by SQLAlchemy."""

import json

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError
from app.models.platform import PlatformSettingRecord, SystemAuditEvent
from app.schemas.common import OptimizerWeights, PlatformSettingsPayload

SETTINGS_KEY = "platform_config"


def default_platform_settings() -> PlatformSettingsPayload:
    """Build default operational settings without exposing secrets."""
    cfg = get_settings()
    return PlatformSettingsPayload(
        monitoring_interval_sec=5,
        agent_mode="approval_required",
        llm_provider=cfg.llm_provider,
        checkout_sla_ms=600,
        max_background_deferral_sec=300,
        rescheduling_cooldown_sec=30,
        migration_budget_per_cycle=2,
        theme_preference="dark",
        optimizer_weights=OptimizerWeights(
            sla=0.35,
            interference=0.25,
            balance=0.15,
            cost=0.15,
            migration=0.10,
        ),
    )


def get_platform_settings(db: Session) -> PlatformSettingsPayload:
    """Load persisted settings or initialize defaults if absent."""
    record = db.get(PlatformSettingRecord, SETTINGS_KEY)
    if record is None:
        defaults = default_platform_settings()
        record = PlatformSettingRecord(
            key=SETTINGS_KEY,
            value_json=defaults.model_dump_json(),
        )
        db.add(record)
        db.commit()
        return defaults
    return PlatformSettingsPayload.model_validate_json(record.value_json)


def update_platform_settings(
    db: Session,
    payload: PlatformSettingsPayload,
) -> PlatformSettingsPayload:
    """Validate and persist updated platform settings with audit logging."""
    w = payload.optimizer_weights
    weight_sum = w.sla + w.interference + w.balance + w.cost + w.migration
    if abs(weight_sum - 1.0) > 1e-3:
        raise ValidationDomainError(
            message="Optimizer objective weights must sum to 1.0.",
            details={"weight_sum": round(weight_sum, 4)},
        )

    record = db.get(PlatformSettingRecord, SETTINGS_KEY)
    serialized = json.dumps(payload.model_dump())
    if record is None:
        record = PlatformSettingRecord(key=SETTINGS_KEY, value_json=serialized)
        db.add(record)
    else:
        record.value_json = serialized

    db.add(
        SystemAuditEvent(
            event_type="settings_updated",
            source="settings_api",
            severity="info",
            message=(
                f"Updated platform settings (agent_mode={payload.agent_mode}, "
                f"checkout_sla_ms={payload.checkout_sla_ms}, "
                f"llm_provider={payload.llm_provider})."
            ),
        )
    )
    db.commit()
    return payload
