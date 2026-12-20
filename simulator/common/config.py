from pydantic_settings import BaseSettings, SettingsConfigDict


class SimSettings(BaseSettings):
    """Environment-driven settings shared by independent Northstar simulator services."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    simulator_database_url: str = "sqlite:///./data/northstar_sim.db"
    pulsetrace_api_url: str = "http://127.0.0.1:8000"
    otel_exporter_otlp_endpoint: str = ""
    pulsetrace_log_level: str = "INFO"

    api_gateway_url: str = "http://127.0.0.1:8101"
    order_service_url: str = "http://127.0.0.1:8102"
    inventory_service_url: str = "http://127.0.0.1:8103"
    payment_service_url: str = "http://127.0.0.1:8104"
    warehouse_service_url: str = "http://127.0.0.1:8105"
    finance_service_url: str = "http://127.0.0.1:8106"

    # Explicit safety guard for Phase 3 Scenario Laboratory
    simulator_fault_injection_enabled: bool = False
    simulator_environment_tag: str = "local-sandbox"
    report_telemetry_to_backend: bool = True
    http_timeout_seconds: float = 10.0


def get_sim_settings() -> SimSettings:
    return SimSettings()
