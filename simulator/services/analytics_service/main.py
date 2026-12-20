"""Analytics & Reporting Service (port 8112): cross-service KPI & financial snapshots."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends
from sqlalchemy import JSON, DateTime, String, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.outbox import make_inbox_model
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AnalyticsBase(DeclarativeBase):
    """Tables owned exclusively by analytics-service."""


SimAnalyticsInbox = make_inbox_model(AnalyticsBase)


class SimKpiSnapshot(AnalyticsBase):
    __tablename__ = "sim_kpi_snapshots"

    snapshot_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    report_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    period_key: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


def init_analytics_db() -> None:
    init_service_tables("analytics-service", AnalyticsBase)


get_db = make_service_db_dependency("analytics-service")

app, tracer = create_simulator_app(
    service_name="analytics-service",
    title="Northstar Analytics & Reporting Service",
    description="Generates read-only financial & operational snapshots via service HTTP APIs.",
    init_hook=init_analytics_db,
)


@app.post("/reports/financial/{period_key}")
def generate_financial_report(period_key: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_sim_settings()
    with tracer.start_as_current_span("analytics.generate_financial_report"):
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(
                    f"{settings.finance_service_url.rstrip('/')}/ledger/reports/{period_key}",
                    headers=inject_trace_headers(),
                )
                resp.raise_for_status()
                report_data = resp.json()
        except httpx.HTTPError as exc:
            raise ServiceError(
                status_code=503,
                code="FINANCE_UNAVAILABLE",
                message="Analytics could not retrieve trial balance from finance-service.",
            ) from exc

        snap_id = f"SNP-{uuid.uuid4().hex[:10].upper()}"
        snap = SimKpiSnapshot(
            snapshot_id=snap_id,
            report_type="FINANCIAL_PERIOD_SUMMARY",
            period_key=period_key,
            metrics_json=report_data,
        )
        db.add(snap)
        db.commit()
        return {"snapshot_id": snap_id, "period_key": period_key, "report": report_data}


@app.get("/snapshots")
def list_snapshots(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(SimKpiSnapshot).order_by(desc(SimKpiSnapshot.created_at)).limit(50)
    ).all()
    return [
        {
            "snapshot_id": r.snapshot_id,
            "report_type": r.report_type,
            "period_key": r.period_key,
            "metrics_json": r.metrics_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
