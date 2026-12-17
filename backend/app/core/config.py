"""Application configuration management using Pydantic Settings."""

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AgenticSched"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_prefix: str = "/api/v1"
    backend_host: str = "127.0.0.1"
    backend_port: int = 18000
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:18000,http://127.0.0.1:18000"
    )

    database_url: str = "sqlite:///./agenticsched.db"

    kube_namespace: str = "ecommerce"
    kube_context: str = "kind-agenticsched"
    gateway_url: str = "http://127.0.0.1:18080"
    prometheus_url: str = "http://127.0.0.1:9090"

    llm_provider: Literal["rule_fallback", "openai", "gemini", "anthropic", "ollama"] = (
        "rule_fallback"
    )
    llm_model: str = ""
    openai_api_key: str = Field(default="", repr=False)
    gemini_api_key: str = Field(default="", repr=False)
    anthropic_api_key: str = Field(default="", repr=False)
    ollama_host: str = ""
    auth_secret_key: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32), repr=False
    )

    @field_validator("api_prefix")
    @classmethod
    def ensure_leading_slash(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned.rstrip("/")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_key_configured(self) -> bool:
        if self.llm_provider == "openai":
            return bool(self.openai_api_key)
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key)
        if self.llm_provider == "anthropic":
            return bool(self.anthropic_api_key)
        if self.llm_provider == "ollama":
            return bool(self.ollama_host)
        return False


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
