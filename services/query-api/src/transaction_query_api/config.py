from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QUERY_API_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    service_name: str = "transaction-query-api"
    environment: Literal["local", "test", "development", "staging", "production"] = "local"
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = Field(default=8080, ge=1, le=65535)
    forwarded_allow_ips: str = "127.0.0.1"

    database_url: str = "sqlite:///./query-api.db"
    auto_create_schema: bool = True
    seed_demo_data: bool = False

    auth_mode: Literal["development", "entra"] = "development"
    entra_tenant_id: str | None = None
    entra_audience: str | None = None
    entra_issuer: str | None = None
    entra_jwks_url: str | None = None
    entra_required_scope: str = Field(default="Transactions.Read", min_length=1)
    entra_unrestricted_role: str = Field(default="Transactions.Read.All", min_length=1)
    entra_customer_ids_claim: str = Field(default="customer_ids", min_length=1)
    auth_clock_skew_seconds: int = Field(default=60, ge=0, le=300)
    jwks_cache_seconds: int = Field(default=300, ge=60, le=86_400)

    api_prefix: str = "/api/v1"
    docs_enabled: bool = True
    max_page_size: int = Field(default=100, ge=1, le=500)
    freshness_threshold_seconds: int = Field(default=900, ge=60, le=86_400)
    enable_hsts: bool = False
    trusted_hosts: list[str] = Field(default_factory=lambda: ["*"])

    @model_validator(mode="after")
    def validate_auth_configuration(self) -> Self:
        protected_environment = self.environment in {"staging", "production"}
        if protected_environment and self.auth_mode != "entra":
            raise ValueError("auth_mode must be 'entra' in staging and production")
        if protected_environment and self.auto_create_schema:
            raise ValueError(
                "auto_create_schema must be false in staging and production; use Alembic"
            )
        if protected_environment and self.seed_demo_data:
            raise ValueError("seed_demo_data must be false in staging and production")
        if protected_environment and self.database_url.startswith("sqlite"):
            raise ValueError("SQLite is not supported in staging and production")
        if self.auth_mode == "entra" and not self.entra_tenant_id:
            raise ValueError("entra_tenant_id is required when auth_mode is 'entra'")
        if self.auth_mode == "entra" and not self.entra_audience:
            raise ValueError("entra_audience is required when auth_mode is 'entra'")
        return self

    @property
    def resolved_entra_issuer(self) -> str:
        if self.entra_issuer:
            return self.entra_issuer.rstrip("/")
        if not self.entra_tenant_id:
            raise RuntimeError("Entra tenant is not configured")
        return f"https://login.microsoftonline.com/{self.entra_tenant_id}/v2.0"

    @property
    def resolved_entra_jwks_url(self) -> str:
        if self.entra_jwks_url:
            return self.entra_jwks_url
        if not self.entra_tenant_id:
            raise RuntimeError("Entra tenant is not configured")
        return (
            f"https://login.microsoftonline.com/{self.entra_tenant_id}"
            "/discovery/v2.0/keys"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
