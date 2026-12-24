from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed, environment-driven settings for the PulseTrace control plane."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    pulsetrace_env: Literal["development", "test", "production"] = "development"
    pulsetrace_log_level: str = "INFO"
    pulsetrace_service_name: str = "pulsetrace-backend"
    pulsetrace_version: str = "1.0.0"

    database_url: str = "sqlite:///./data/pulsetrace.db"
    serverless_demo_mode: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_postgres_driver(cls, v: object) -> object:
        if isinstance(v, str):
            raw = v.strip()
            if raw.startswith("postgres://"):
                return "postgresql+psycopg://" + raw[len("postgres://") :]
            if raw.startswith("postgresql://"):
                return "postgresql+psycopg://" + raw[len("postgresql://") :]
            return raw
        return v

    telemetry_mode: Literal["local", "otlp"] = "local"
    otel_exporter_otlp_endpoint: str = ""
    prometheus_url: str = "http://localhost:9090"
    tempo_url: str = "http://localhost:3200"
    loki_url: str = "http://localhost:3100"

    pulsetrace_cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Authentication, cookies, CSRF & shared rate-limiting controls
    auth_session_ttl_hours: int = Field(default=12, ge=1, le=168)
    auth_cookie_name: str = "pt_session"
    auth_csrf_cookie_name: str = "pt_csrf"
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict"] = "lax"
    auth_rate_limit_max_attempts: int = Field(default=5, ge=2, le=100)
    auth_rate_limit_window_seconds: int = Field(default=300, ge=10, le=3600)

    redis_url: str = ""
    allow_in_memory_rate_limit: bool = True
    rate_limit_pulseql_per_min: int = Field(default=120, ge=5, le=2000)
    rate_limit_ai_per_min: int = Field(default=60, ge=5, le=1000)
    rate_limit_sim_per_min: int = Field(default=60, ge=5, le=1000)
    rate_limit_admin_per_min: int = Field(default=60, ge=5, le=1000)

    # Immutable external audit sink (optional local append-only JSONL or SIEM forwarder)
    audit_export_path: str = ""

    # Data retention policy defaults (days)
    retention_telemetry_days: int = Field(default=14, ge=1, le=365)
    retention_logs_days: int = Field(default=14, ge=1, le=365)
    retention_sessions_days: int = Field(default=30, ge=1, le=365)
    retention_audit_days: int = Field(default=365, ge=30, le=3650)
    retention_incidents_days: int = Field(default=365, ge=30, le=3650)
    retention_ai_logs_days: int = Field(default=90, ge=7, le=3650)

    # PulseQL, AI & OTLP safety boundaries
    pulseql_max_expression_depth: int = Field(default=5, ge=1, le=10)
    pulseql_max_rows: int = Field(default=500, ge=1, le=5000)
    pulseql_query_timeout_seconds: int = Field(default=5, ge=1, le=30)
    otlp_max_payload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    ai_provider: str = "disabled"
    ai_model: str = ""
    ai_api_key: str = ""
    ai_base_url: str = "https://api.openai.com/v1/chat/completions"
    ai_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
    pulsetrace_ingest_token: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        return [
            origin.strip() for origin in self.pulsetrace_cors_origins.split(",") if origin.strip()
        ]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
