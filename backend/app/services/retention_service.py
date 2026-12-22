"""Configurable data retention & lifecycle cleanup service (dry-run by default).

Audit events are NEVER deleted without explicit archival verification (out of scope here)
so the SHA-256 hash chain stays intact.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import (
    AuthSession,
    PulseQLAuditLog,
    TelemetryLogRecord,
    TelemetrySpan,
)


def apply_retention_policy(
    db: Session,
    organization_id: int,
    *,
    dry_run: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Identify (and optionally purge) expired non-immutable records per settings."""
    settings = get_settings()
    ref = now or datetime.now(UTC)

    rules = [
        (
            "telemetry_spans",
            TelemetrySpan,
            TelemetrySpan.started_at,
            settings.retention_telemetry_days,
        ),
        (
            "otlp_logs",
            TelemetryLogRecord,
            TelemetryLogRecord.observed_at,
            settings.retention_logs_days,
        ),
        (
            "auth_sessions",
            AuthSession,
            AuthSession.expires_at,
            settings.retention_sessions_days,
        ),
        (
            "pulseql_audit_logs",
            PulseQLAuditLog,
            PulseQLAuditLog.created_at,
            settings.retention_ai_logs_days,
        ),
    ]

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "executed_at": ref.isoformat(),
        "audit_events_policy": (
            f"PRESERVED_IMMUTABLE ({settings.retention_audit_days}d archive; never purged here)"
        ),
        "tables": {},
    }

    for name, model, ts_col, days in rules:
        cutoff = ref - timedelta(days=max(1, int(days)))
        conds = [ts_col < cutoff]
        if hasattr(model, "organization_id"):
            conds.append(model.organization_id == organization_id)
        count = int(db.scalar(select(func.count(model.id)).where(*conds)) or 0)
        deleted = 0
        if not dry_run and count > 0:
            res = db.execute(delete(model).where(*conds))
            deleted = int(res.rowcount or 0)
        summary["tables"][name] = {
            "retention_days": days,
            "cutoff_utc": cutoff.isoformat(),
            "eligible_rows": count,
            "deleted_rows": deleted,
        }

    if not dry_run:
        db.commit()
    return summary
