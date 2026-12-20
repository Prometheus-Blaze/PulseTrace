"""Fault-injection safety guard & sandbox-only test hook helpers."""

import time
from dataclasses import dataclass

from fastapi import Request

from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError


@dataclass(frozen=True)
class FaultGuardStatus:
    enabled: bool
    environment_tag: str


def check_fault_injection_allowed() -> FaultGuardStatus:
    """Enforce ADR/SECURITY guardrails: fault hooks stay strictly disabled outside sandbox runs."""
    settings = get_sim_settings()
    allowed = (
        settings.simulator_fault_injection_enabled
        and settings.simulator_environment_tag == "local-sandbox"
    )
    return FaultGuardStatus(enabled=allowed, environment_tag=settings.simulator_environment_tag)


def maybe_apply_sandbox_fault(request: Request, *, target_service: str) -> None:
    """Honor `X-Sim-Fault` ONLY when sandbox fault injection is explicitly enabled."""
    if not check_fault_injection_allowed().enabled:
        return
    raw = request.headers.get("X-Sim-Fault", "").strip()
    if not raw:
        return
    for directive in raw.split(","):
        token = directive.strip()
        if not token:
            continue
        if token == f"{target_service}:timeout" or (
            target_service == "payment-service" and token == "payment_timeout"
        ):
            time.sleep(2.5)
        elif token == f"{target_service}:error" or (
            target_service == "warehouse-service" and token == "warehouse_error"
        ):
            raise ServiceError(
                status_code=503,
                code="SIMULATED_SERVICE_FAILURE",
                message=f"Sandbox fault injected: {target_service} failed.",
            )
        elif token == f"{target_service}:unavailable" or (
            target_service == "inventory-service" and token == "inventory_unavailable"
        ):
            raise ServiceError(
                status_code=503,
                code="SIMULATED_SERVICE_UNAVAILABLE",
                message=f"Sandbox fault injected: {target_service} unavailable.",
            )
