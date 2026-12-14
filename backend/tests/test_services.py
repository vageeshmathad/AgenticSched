"""Unit tests for backend configuration, catalog, and settings validation."""

from app.core.config import Settings
from app.services.service_catalog import MICROSERVICE_BLUEPRINTS, SERVICE_CHAIN_BLUEPRINTS


def test_settings_normalizes_api_prefix() -> None:
    cfg = Settings(api_prefix="api/v1/")
    assert cfg.api_prefix == "/api/v1"
    assert cfg.llm_key_configured is False


def test_service_catalog_contains_required_chains() -> None:
    chain_ids = {c.id for c in SERVICE_CHAIN_BLUEPRINTS}
    assert chain_ids == {"login", "browse", "cart", "checkout", "background"}
    service_ids = {s.id for s in MICROSERVICE_BLUEPRINTS}
    expected_services = {
        "gateway",
        "authentication",
        "cart",
        "inventory",
        "pricing",
        "payment",
        "shipping",
        "order",
    }
    assert expected_services <= service_ids
