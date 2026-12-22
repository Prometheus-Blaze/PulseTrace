"""Fault-injection safety guard, runtime fault registry, and sandbox-only hook helpers."""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from opentelemetry import trace

from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError

SUPPORTED_FAULT_TYPES: dict[str, dict[str, Any]] = {
    "latency": {
        "label": "Artificial Request Latency",
        "unit": "ms",
        "default_intensity": 600.0,
        "max_intensity": 10000.0,
    },
    "http_error_rate": {
        "label": "Elevated HTTP Error Rate",
        "unit": "probability (0-1)",
        "default_intensity": 0.4,
        "max_intensity": 1.0,
    },
    "http_5xx": {
        "label": "HTTP 5xx Responses",
        "unit": "status",
        "default_intensity": 500.0,
        "max_intensity": 504.0,
    },
    "service_unavailable": {
        "label": "Service Unavailability",
        "unit": "status",
        "default_intensity": 503.0,
        "max_intensity": 503.0,
    },
    "request_timeout": {
        "label": "Request Timeout",
        "unit": "ms",
        "default_intensity": 2500.0,
        "max_intensity": 10000.0,
    },
    "db_operation_delay": {
        "label": "Database Operation Delay",
        "unit": "ms/query",
        "default_intensity": 450.0,
        "max_intensity": 5000.0,
    },
    "pool_exhaustion": {
        "label": "Connection-Pool Exhaustion Simulation",
        "unit": "wait ms",
        "default_intensity": 800.0,
        "max_intensity": 5000.0,
    },
    "inventory_failure": {
        "label": "Inventory Processing Failure",
        "unit": "probability (0-1)",
        "default_intensity": 1.0,
        "max_intensity": 1.0,
    },
    "payment_failure": {
        "label": "Payment Processing Failure",
        "unit": "probability (0-1)",
        "default_intensity": 1.0,
        "max_intensity": 1.0,
    },
    "warehouse_delay": {
        "label": "Warehouse Fulfilment Delay",
        "unit": "ms",
        "default_intensity": 900.0,
        "max_intensity": 10000.0,
    },
    "finance_posting_failure": {
        "label": "Finance Posting Failure",
        "unit": "probability (0-1)",
        "default_intensity": 1.0,
        "max_intensity": 1.0,
    },
    "integration_delivery_failure": {
        "label": "Integration Delivery Failure",
        "unit": "probability (0-1)",
        "default_intensity": 1.0,
        "max_intensity": 1.0,
    },
}


@dataclass(frozen=True)
class FaultGuardStatus:
    enabled: bool
    environment_tag: str


@dataclass
class ActiveFaultEntry:
    fault_id: str
    target_service: str
    fault_type: str
    intensity: float
    started_at: datetime
    expires_at: datetime
    params: dict[str, Any] = field(default_factory=dict)


_fault_lock = threading.Lock()
_active_faults: dict[str, dict[str, ActiveFaultEntry]] = {}
_pool_semaphores: dict[str, threading.Semaphore] = {}


def check_fault_injection_allowed() -> FaultGuardStatus:
    """Enforce ADR/SECURITY guardrails: fault hooks stay strictly disabled outside sandbox runs."""
    settings = get_sim_settings()
    allowed = (
        settings.simulator_fault_injection_enabled
        and settings.simulator_environment_tag == "local-sandbox"
    )
    return FaultGuardStatus(enabled=allowed, environment_tag=settings.simulator_environment_tag)


def _prune_expired_locked(now: datetime) -> None:
    for svc in list(_active_faults.keys()):
        entries = _active_faults[svc]
        expired = [fid for fid, entry in entries.items() if entry.expires_at <= now]
        for fid in expired:
            entries.pop(fid, None)
        if not entries:
            _active_faults.pop(svc, None)


def register_runtime_fault(
    *,
    fault_id: str,
    target_service: str,
    fault_type: str,
    intensity: float,
    ttl_seconds: int = 120,
    params: dict[str, Any] | None = None,
) -> ActiveFaultEntry:
    if not check_fault_injection_allowed().enabled:
        raise ServiceError(
            status_code=403,
            code="FAULT_INJECTION_DISABLED",
            message="Fault injection is disabled outside local-sandbox.",
        )
    if fault_type not in SUPPORTED_FAULT_TYPES:
        raise ServiceError(
            status_code=400,
            code="UNSUPPORTED_FAULT_TYPE",
            message=f"Unsupported fault_type: {fault_type}",
        )
    bounded_ttl = max(5, min(int(ttl_seconds), 900))
    now = datetime.now(UTC)
    entry = ActiveFaultEntry(
        fault_id=fault_id,
        target_service=target_service,
        fault_type=fault_type,
        intensity=float(intensity),
        started_at=now,
        expires_at=now + timedelta(seconds=bounded_ttl),
        params=params or {},
    )
    with _fault_lock:
        _prune_expired_locked(now)
        _active_faults.setdefault(target_service, {})[fault_id] = entry
    return entry


def deactivate_runtime_fault(fault_id: str, *, target_service: str | None = None) -> bool:
    removed = False
    with _fault_lock:
        now = datetime.now(UTC)
        _prune_expired_locked(now)
        services = [target_service] if target_service else list(_active_faults.keys())
        for svc in services:
            if svc in _active_faults and fault_id in _active_faults[svc]:
                _active_faults[svc].pop(fault_id, None)
                removed = True
                if not _active_faults[svc]:
                    _active_faults.pop(svc, None)
    return removed


def clear_runtime_faults(target_service: str | None = None) -> int:
    with _fault_lock:
        if target_service:
            count = len(_active_faults.pop(target_service, {}))
            return count
        count = sum(len(entries) for entries in _active_faults.values())
        _active_faults.clear()
        return count


def list_runtime_faults(target_service: str | None = None) -> list[ActiveFaultEntry]:
    with _fault_lock:
        _prune_expired_locked(datetime.now(UTC))
        if target_service:
            return list(_active_faults.get(target_service, {}).values())
        return [entry for entries in _active_faults.values() for entry in entries.values()]


def apply_db_fault_hook(target_service: str) -> None:
    """Apply active `db_operation_delay` or `pool_exhaustion` during SQL execution."""
    if not check_fault_injection_allowed().enabled:
        return
    entries = list_runtime_faults(target_service)
    for entry in entries:
        if entry.fault_type == "db_operation_delay":
            delay_ms = max(10.0, min(entry.intensity, 5000.0))
            time.sleep(delay_ms / 1000.0)
            span = trace.get_current_span()
            if span and span.is_recording():
                from simulator.common.config import get_sim_settings

                db_url = get_sim_settings().simulator_database_url or ""
                db_sys = "postgresql" if db_url.startswith("postgresql") else "sqlite"
                span.set_attribute("db.fault_delay_ms", delay_ms)
                span.set_attribute("db.system", db_sys)
        elif entry.fault_type == "pool_exhaustion":
            sem = _pool_semaphores.setdefault(target_service, threading.Semaphore(1))
            wait_s = min(max(entry.intensity, 100.0), 3000.0) / 1000.0
            acquired = sem.acquire(timeout=wait_s)
            if not acquired:
                raise ServiceError(
                    status_code=503,
                    code="SIMULATED_POOL_EXHAUSTION",
                    message=f"Connection pool exhausted on {target_service}.",
                )
            try:
                time.sleep(min(wait_s * 0.5, 0.5))
            finally:
                sem.release()


def _apply_runtime_http_fault(entry: ActiveFaultEntry, target_service: str) -> None:
    ft = entry.fault_type
    intensity = entry.intensity
    span = trace.get_current_span()

    if ft == "latency":
        delay_ms = max(10.0, min(intensity, 10000.0))
        time.sleep(delay_ms / 1000.0)
        if span and span.is_recording():
            span.set_attribute("fault.injected_latency_ms", delay_ms)
    elif ft == "warehouse_delay" and target_service == "warehouse-service":
        delay_ms = max(10.0, min(intensity, 10000.0))
        time.sleep(delay_ms / 1000.0)
    elif ft == "request_timeout":
        delay_ms = max(1200.0, min(intensity, 8000.0))
        time.sleep(delay_ms / 1000.0)
        raise ServiceError(
            status_code=504,
            code="SIMULATED_REQUEST_TIMEOUT",
            message=f"Sandbox fault injected: {target_service} request timed out.",
        )
    elif ft == "http_error_rate":
        prob = min(max(intensity, 0.0), 1.0)
        if random.random() < prob:
            raise ServiceError(
                status_code=500,
                code="SIMULATED_HTTP_ERROR_RATE",
                message=f"Sandbox fault injected: probabilistic HTTP 500 on {target_service}.",
            )
    elif ft == "http_5xx":
        code = int(intensity) if intensity in {500, 502, 503, 504} else 500
        raise ServiceError(
            status_code=code,
            code="SIMULATED_HTTP_5XX",
            message=f"Sandbox fault injected: HTTP {code} on {target_service}.",
        )
    elif ft == "service_unavailable":
        raise ServiceError(
            status_code=503,
            code="SIMULATED_SERVICE_UNAVAILABLE",
            message=f"Sandbox fault injected: {target_service} unavailable.",
        )
    elif ft == "inventory_failure" and target_service == "inventory-service":
        if random.random() < min(max(intensity, 0.0), 1.0):
            raise ServiceError(
                status_code=503,
                code="SIMULATED_INVENTORY_FAILURE",
                message="Sandbox fault injected: inventory processing failure.",
            )
    elif ft == "payment_failure" and target_service == "payment-service":
        if random.random() < min(max(intensity, 0.0), 1.0):
            raise ServiceError(
                status_code=502,
                code="SIMULATED_PAYMENT_FAILURE",
                message="Sandbox fault injected: payment processing failure.",
            )
    elif ft == "finance_posting_failure" and target_service == "finance-service":
        if random.random() < min(max(intensity, 0.0), 1.0):
            raise ServiceError(
                status_code=500,
                code="SIMULATED_FINANCE_POSTING_FAILURE",
                message="Sandbox fault injected: finance posting failure.",
            )
    elif ft == "integration_delivery_failure" and target_service == "integration-gateway":
        if random.random() < min(max(intensity, 0.0), 1.0):
            raise ServiceError(
                status_code=502,
                code="SIMULATED_INTEGRATION_FAILURE",
                message="Sandbox fault injected: integration delivery failure.",
            )


def maybe_apply_sandbox_fault(request: Request, *, target_service: str) -> None:
    """Honor `X-Sim-Fault` headers AND active runtime faults ONLY in local-sandbox."""
    if not check_fault_injection_allowed().enabled:
        return

    for entry in list_runtime_faults(target_service):
        _apply_runtime_http_fault(entry, target_service)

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
