"""SLO & SLA evaluation and error-budget consumption calculator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.db.models import (
    BusinessProcess,
    Incident,
    IntegrationMessageRecord,
    ProcessTransaction,
    ScheduledJobRun,
    SLODefinition,
    TelemetrySpan,
)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def evaluate_slos(db: Session, org_id: int) -> list[dict[str, Any]]:
    """Evaluate all configured technical SLOs and contractual SLAs from persisted events."""
    defs = db.scalars(
        select(SLODefinition)
        .where(SLODefinition.organization_id == org_id)
        .order_by(SLODefinition.id)
    ).all()
    now = datetime.now(UTC)
    results: list[dict[str, Any]] = []

    for d in defs:
        since = now - timedelta(days=max(1, d.window_days))
        actual_value: float | None = None
        sample_size = 0
        error_budget_total_pct: float | None = None
        error_budget_consumed_pct: float | None = None
        error_budget_remaining_pct: float | None = None
        met: bool | None = None
        methodology = ""

        if d.metric_name == "availability_pct":
            stmt = select(TelemetrySpan).where(
                TelemetrySpan.organization_id == org_id,
                TelemetrySpan.started_at >= since,
            )
            if d.target_service:
                stmt = stmt.where(TelemetrySpan.service_name == d.target_service)
            spans = db.scalars(stmt).all()
            sample_size = len(spans)
            if sample_size > 0:
                errs = sum(1 for s in spans if s.status_code.upper() == "ERROR")
                actual_value = round(((sample_size - errs) / sample_size) * 100.0, 3)
                err_pct = (errs / sample_size) * 100.0
                error_budget_total_pct = round(max(100.0 - d.target_value, 0.01), 3)
                consumed = round((err_pct / error_budget_total_pct) * 100.0, 2)
                error_budget_consumed_pct = min(consumed, 999.0)
                error_budget_remaining_pct = round(max(0.0, 100.0 - consumed), 2)
                met = actual_value >= d.target_value
            methodology = (
                "((total_spans - error_spans) / total_spans) * 100; budget = 100 - target_pct"
            )

        elif d.metric_name == "p95_latency_ms":
            m = compute_telemetry_metrics(
                db,
                org_id,
                window_minutes=min(d.window_days * 1440, 10080),
                service_name=d.target_service,
            )
            sample_size = int(m["total_spans"])
            if sample_size > 0:
                actual_value = float(m["p95_ms"])
                met = actual_value <= d.target_value
                ratio = max(0.0, (actual_value - d.target_value) / max(d.target_value, 1.0)) * 100.0
                error_budget_total_pct = 100.0
                error_budget_consumed_pct = round(ratio, 2)
                error_budget_remaining_pct = round(max(0.0, 100.0 - ratio), 2)
            methodology = "Interpolated p95 span duration (ms) <= target threshold"

        elif d.metric_name == "mtta_seconds":
            incs = db.scalars(
                select(Incident).where(
                    Incident.organization_id == org_id,
                    Incident.created_at >= since,
                    Incident.acknowledged_at.is_not(None),
                )
            ).all()
            sample_size = len(incs)
            if sample_size > 0:
                vals = [
                    max(
                        0.0,
                        (
                            _ensure_utc(i.acknowledged_at) - _ensure_utc(i.created_at)
                        ).total_seconds(),
                    )
                    for i in incs
                    if i.acknowledged_at is not None
                ]
                actual_value = round(sum(vals) / len(vals), 2)
                met = actual_value <= d.target_value
            methodology = (
                "Mean (acknowledged_at - created_at) seconds across acknowledged incidents"
            )

        elif d.metric_name == "mttr_seconds":
            incs = db.scalars(
                select(Incident).where(
                    Incident.organization_id == org_id,
                    Incident.created_at >= since,
                    Incident.resolved_at.is_not(None),
                )
            ).all()
            sample_size = len(incs)
            if sample_size > 0:
                vals = [
                    max(
                        0.0,
                        (_ensure_utc(i.resolved_at) - _ensure_utc(i.created_at)).total_seconds(),
                    )
                    for i in incs
                    if i.resolved_at is not None
                ]
                actual_value = round(sum(vals) / len(vals), 2)
                met = actual_value <= d.target_value
            methodology = "Mean (resolved_at - created_at) seconds across resolved incidents"

        elif d.metric_name == "process_completion_pct":
            stmt = select(ProcessTransaction).where(
                ProcessTransaction.organization_id == org_id,
                ProcessTransaction.started_at >= since,
            )
            if d.process_code:
                bp = db.scalar(
                    select(BusinessProcess).where(
                        BusinessProcess.organization_id == org_id,
                        BusinessProcess.code == d.process_code,
                    )
                )
                if bp is not None:
                    stmt = stmt.where(ProcessTransaction.process_id == bp.id)
                else:
                    stmt = stmt.where(ProcessTransaction.process_id == -1)
            txs = db.scalars(stmt).all()
            sample_size = len(txs)
            if sample_size > 0:
                ok = sum(1 for t in txs if t.status == "COMPLETED")
                actual_value = round((ok / sample_size) * 100.0, 2)
                met = actual_value >= d.target_value
                error_budget_total_pct = round(max(100.0 - d.target_value, 0.1), 2)
                fail_pct = ((sample_size - ok) / sample_size) * 100.0
                consumed = round((fail_pct / error_budget_total_pct) * 100.0, 2)
                error_budget_consumed_pct = min(consumed, 999.0)
                error_budget_remaining_pct = round(max(0.0, 100.0 - consumed), 2)
            methodology = "(COMPLETED ProcessTransactions / Total ProcessTransactions) * 100"

        elif d.metric_name == "integration_success_pct":
            msgs = db.scalars(
                select(IntegrationMessageRecord).where(
                    IntegrationMessageRecord.organization_id == org_id,
                    IntegrationMessageRecord.created_at >= since,
                )
            ).all()
            sample_size = len(msgs)
            if sample_size > 0:
                ok = sum(1 for m in msgs if m.status in {"DELIVERED", "ACKNOWLEDGED"})
                actual_value = round((ok / sample_size) * 100.0, 2)
                met = actual_value >= d.target_value
            methodology = "(DELIVERED messages / Total IntegrationMessageRecords) * 100"

        elif d.metric_name == "job_success_pct":
            jobs = db.scalars(
                select(ScheduledJobRun).where(
                    ScheduledJobRun.organization_id == org_id,
                    ScheduledJobRun.started_at >= since,
                )
            ).all()
            sample_size = len(jobs)
            if sample_size > 0:
                ok = sum(1 for j in jobs if j.status == "SUCCEEDED")
                actual_value = round((ok / sample_size) * 100.0, 2)
                met = actual_value >= d.target_value
            methodology = "(SUCCEEDED job runs / Total ScheduledJobRuns) * 100"

        results.append(
            {
                "slo_key": d.slo_key,
                "name": d.name,
                "objective_type": d.objective_type,
                "target_service": d.target_service,
                "process_code": d.process_code,
                "metric_name": d.metric_name,
                "target_value": d.target_value,
                "window_days": d.window_days,
                "actual_value": actual_value,
                "sample_size": sample_size,
                "met": met,
                "breached": (met is False),
                "error_budget_total_pct": error_budget_total_pct,
                "error_budget_consumed_pct": error_budget_consumed_pct,
                "error_budget_remaining_pct": error_budget_remaining_pct,
                "calculation_methodology": methodology,
            }
        )
    return results
