"""Fault-injection safety guard interface (active hooks are implemented in Phase 3)."""

from dataclasses import dataclass

from simulator.common.config import get_sim_settings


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
