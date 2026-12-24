"""PulseTrace control-plane self-observability & Platform Health endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.config import get_settings
from backend.app.core.rate_limiter import get_rate_limiter
from backend.app.core.rbac import require_permission
from backend.app.core.self_telemetry import get_self_telemetry, measure_db_ping
from backend.app.db.models import (
    Organization,
    TelemetryLogRecord,
    TelemetryMetricSample,
    TelemetrySpan,
    User,
)
from backend.app.db.session import get_db

router = APIRouter(prefix="/platform", tags=["platform-health"])


class SelfCheckRequest(BaseModel):
    simulate_worker_warning: bool = False


@router.get("/health")
def get_platform_health(
    _user: User = Depends(require_permission("ops:read")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return isolated PulseTrace internal health separated from Northstar & external OTLP."""
    settings = get_settings()
    db_ok = True
    db_ping_ms = 0.0
    try:
        db_ping_ms = measure_db_ping(lambda: db.execute(text("SELECT 1")))
    except Exception:
        db_ok = False

    snap = get_self_telemetry().snapshot()
    northstar_span_count = int(
        db.scalar(
            select(func.count(TelemetrySpan.id)).where(
                TelemetrySpan.organization_id == org.id,
                TelemetrySpan.service_name.notlike("ext-%"),
            )
        )
        or 0
    )
    external_span_count = int(
        db.scalar(
            select(func.count(TelemetrySpan.id)).where(
                TelemetrySpan.organization_id == org.id,
                TelemetrySpan.service_name.like("ext-%"),
            )
        )
        or 0
    )
    external_metric_count = int(
        db.scalar(
            select(func.count(TelemetryMetricSample.id)).where(
                TelemetryMetricSample.organization_id == org.id
            )
        )
        or 0
    )
    external_log_count = int(
        db.scalar(
            select(func.count(TelemetryLogRecord.id)).where(
                TelemetryLogRecord.organization_id == org.id
            )
        )
        or 0
    )

    limiter = get_rate_limiter()
    ai_configured = settings.ai_provider != "disabled" and bool(settings.ai_api_key)
    status_label = "OPERATIONAL" if db_ok and snap["api"]["error_rate_5xx"] < 0.05 else "DEGRADED"

    return {
        "status": status_label,
        "version": settings.pulsetrace_version,
        "environment": settings.pulsetrace_env,
        "deployment_mode": (
            "vercel_serverless_demo"
            if settings.serverless_demo_mode
            else "persistent_service_mesh"
        ),
        "database": {
            "dialect": db.bind.dialect.name if db.bind else "unknown",
            "ready": db_ok,
            "ping_ms": db_ping_ms,
        },
        "rate_limiter": {
            "backend": limiter.backend_name,
            "redis_configured": bool(settings.redis_url.strip()),
        },
        "ai_provider": {
            "provider": settings.ai_provider,
            "configured": ai_configured,
            "mode": "live_llm" if ai_configured else "deterministic_fallback",
        },
        "telemetry_isolation": {
            "pulsetrace_internal": {
                "api_requests": snap["api"]["total_requests"],
                "contaminates_northstar_rca": False,
            },
            "northstar_enterprise": {
                "span_count": northstar_span_count,
                "used_for_anomaly_rca": True,
            },
            "external_otlp": {
                "span_count": external_span_count,
                "metric_samples": external_metric_count,
                "log_records": external_log_count,
                "source_prefix": "ext-* / OTLP/HTTP",
            },
        },
        "retention_policy_days": {
            "telemetry_spans": settings.retention_telemetry_days,
            "otlp_logs": settings.retention_logs_days,
            "auth_sessions": settings.retention_sessions_days,
            "audit_events": settings.retention_audit_days,
            "incidents": settings.retention_incidents_days,
            "ai_and_pulseql_logs": settings.retention_ai_logs_days,
        },
        "self_metrics": snap,
    }


@router.post("/self-check")
def trigger_dev_self_check(
    payload: SelfCheckRequest,
    _user: User = Depends(require_permission("simulation:control")),
) -> dict[str, Any]:
    """Trigger a controlled internal self-observability probe (dev/test sandbox only)."""
    settings = get_settings()
    if settings.pulsetrace_env == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-failure probes are disabled in production mode.",
        )
    if payload.simulate_worker_warning:
        get_self_telemetry().record_worker_failure(
            "self-check-probe",
            "Simulated isolated worker failure probe (does not impact Northstar).",
        )
    return {
        "probe_executed": True,
        "simulate_worker_warning": payload.simulate_worker_warning,
        "snapshot": get_self_telemetry().snapshot(),
    }
