"""Scheduled Job Processor Service (port 8111): batch sweeps, R2R close & run history."""

import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.process_reporter import report_process_stage
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import current_trace_ids, inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SchedulerBase(DeclarativeBase):
    """Tables owned exclusively by job-scheduler."""


class SimJobDefinition(SchedulerBase):
    __tablename__ = "sim_job_definitions"

    job_code: Mapped[str] = mapped_column(String(80), primary_key=True)
    job_name: Mapped[str] = mapped_column(String(160), nullable=False)
    schedule_cron: Mapped[str] = mapped_column(String(60), nullable=False)
    owner_team: Mapped[str] = mapped_column(String(60), nullable=False)
    expected_max_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=5000.0)


class SimJobRun(SchedulerBase):
    __tablename__ = "sim_job_runs"

    job_run_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    job_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


SEED_JOBS = [
    (
        "r2r_period_close",
        "Record-to-Report Reconciliation & Period Close",
        "0 23 * * *",
        "finance-sys",
        8000.0,
    ),
    ("outbox_sweep", "Transactional Outbox Flush Sweep", "*/1 * * * *", "integration-team", 3000.0),
    (
        "inventory_reorder_scan",
        "Inventory Low-Stock Reorder Scan",
        "0 * * * *",
        "warehouse-ops",
        4000.0,
    ),
]


def _seed_jobs(db: Session) -> None:
    for code, name, cron, team, max_ms in SEED_JOBS:
        if db.get(SimJobDefinition, code) is None:
            db.add(
                SimJobDefinition(
                    job_code=code,
                    job_name=name,
                    schedule_cron=cron,
                    owner_team=team,
                    expected_max_duration_ms=max_ms,
                )
            )
    db.commit()


def init_scheduler_db() -> None:
    init_service_tables("job-scheduler", SchedulerBase, seed_fn=_seed_jobs)


get_db = make_service_db_dependency("job-scheduler")

app, tracer = create_simulator_app(
    service_name="job-scheduler",
    title="Northstar Scheduled Job Processor",
    description=(
        "Executes scheduled R2R close, outbox sweeps, and inventory scans with run history."
    ),
    init_hook=init_scheduler_db,
)


class TriggerJobIn(BaseModel):
    period_key: str | None = Field(default=None, max_length=40)


def _mirror_job_run(defn: SimJobDefinition, run: SimJobRun) -> None:
    settings = get_sim_settings()
    if not settings.report_telemetry_to_backend or not settings.pulsetrace_api_url:
        return
    try:
        with httpx.Client(timeout=2.0) as client:
            client.post(
                f"{settings.pulsetrace_api_url.rstrip('/')}/api/v1/jobs/runs",
                json={
                    "job_run_id": run.job_run_id,
                    "job_code": run.job_code,
                    "job_name": defn.job_name,
                    "status": run.status,
                    "scheduled_for": run.scheduled_for.isoformat(),
                    "started_at": run.started_at.isoformat(),
                    "completed_at": run.completed_at.isoformat() if run.completed_at else None,
                    "duration_ms": run.duration_ms,
                    "retry_count": run.retry_count,
                    "summary_json": run.summary_json,
                    "error_message": run.error_message,
                },
                headers=inject_trace_headers(),
            )
    except httpx.HTTPError:
        return


@app.get("/jobs")
def list_jobs(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(SimJobDefinition).order_by(SimJobDefinition.job_code)).all()
    return [
        {
            "job_code": r.job_code,
            "job_name": r.job_name,
            "schedule_cron": r.schedule_cron,
            "owner_team": r.owner_team,
            "expected_max_duration_ms": r.expected_max_duration_ms,
        }
        for r in rows
    ]


@app.get("/jobs/runs")
def list_job_runs(
    job_code: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(SimJobRun)
    if job_code:
        stmt = stmt.where(SimJobRun.job_code == job_code)
    rows = db.scalars(stmt.order_by(desc(SimJobRun.started_at)).limit(limit)).all()
    return [
        {
            "job_run_id": r.job_run_id,
            "job_code": r.job_code,
            "status": r.status,
            "duration_ms": r.duration_ms,
            "retry_count": r.retry_count,
            "summary_json": r.summary_json,
            "error_message": r.error_message,
        }
        for r in rows
    ]


@app.post("/jobs/{job_code}/run")
def run_job(
    job_code: str,
    payload: TriggerJobIn | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_sim_settings()
    defn = db.get(SimJobDefinition, job_code)
    if defn is None:
        raise ServiceError(
            status_code=404, code="JOB_NOT_FOUND", message=f"Job '{job_code}' not found."
        )

    now = _utc_now()
    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
    run = SimJobRun(
        job_run_id=run_id,
        job_code=job_code,
        status="RUNNING",
        scheduled_for=now,
        started_at=now,
    )
    db.add(run)
    db.commit()

    t0 = time.perf_counter()
    trace_id, _ = current_trace_ids()
    with tracer.start_as_current_span(f"job.{job_code}") as span:
        span.set_attribute("job.run_id", run_id)
        try:
            summary: dict[str, Any] = {}
            with httpx.Client(timeout=settings.http_timeout_seconds) as client:
                if job_code == "r2r_period_close":
                    period_key = (
                        payload.period_key
                        if payload and payload.period_key
                        else f"{now.year:04d}-{now.month:02d}"
                    )
                    tx_key = f"R2R-{period_key}-{run_id}"
                    ids_ctx = {"period_key": period_key}

                    report_process_stage(
                        process_code="RECORD_TO_REPORT",
                        transaction_key=tx_key,
                        stage_code="JOURNAL_CAPTURE",
                        ci_key="finance-service",
                        stage_status="SUCCEEDED",
                        transaction_status="IN_PROGRESS",
                        message=f"Captured sub-ledger journals for {period_key}.",
                        extra_ids=ids_ctx,
                    )
                    report_process_stage(
                        process_code="RECORD_TO_REPORT",
                        transaction_key=tx_key,
                        stage_code="LEDGER_POSTING",
                        ci_key="finance-service",
                        stage_status="SUCCEEDED",
                        message=f"Verified posted journals for {period_key}.",
                        extra_ids=ids_ctx,
                    )

                    rec_resp = client.post(
                        f"{settings.finance_service_url.rstrip('/')}/ledger/reconcile",
                        params={"period_key": period_key},
                        headers=inject_trace_headers(),
                    )
                    rec_resp.raise_for_status()
                    rec_data = rec_resp.json()
                    if not rec_data["reconciled"]:
                        msg = (
                            f"Reconciliation found {rec_data['exception_count']} exception(s) "
                            f"in period {period_key}."
                        )
                        report_process_stage(
                            process_code="RECORD_TO_REPORT",
                            transaction_key=tx_key,
                            stage_code="ACCOUNT_RECONCILIATION",
                            ci_key="job-scheduler",
                            stage_status="FAILED",
                            transaction_status="FAILED",
                            message=msg,
                            failure_reason=msg,
                            extra_ids=ids_ctx,
                        )
                        run.status = "FAILED"
                        run.completed_at = _utc_now()
                        run.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                        run.summary_json = rec_data
                        run.error_message = msg
                        db.commit()
                        _mirror_job_run(defn, run)
                        raise ServiceError(
                            status_code=409,
                            code="R2R_RECONCILIATION_EXCEPTION",
                            message=msg,
                            details=rec_data,
                        )

                    report_process_stage(
                        process_code="RECORD_TO_REPORT",
                        transaction_key=tx_key,
                        stage_code="ACCOUNT_RECONCILIATION",
                        ci_key="job-scheduler",
                        stage_status="SUCCEEDED",
                        message=f"Reconciled {rec_data['journals_checked']} journals cleanly.",
                        extra_ids=ids_ctx,
                    )

                    close_resp = client.post(
                        f"{settings.finance_service_url.rstrip('/')}/ledger/periods/{period_key}/close",
                        headers=inject_trace_headers(),
                    )
                    close_resp.raise_for_status()
                    close_data = close_resp.json()
                    report_process_stage(
                        process_code="RECORD_TO_REPORT",
                        transaction_key=tx_key,
                        stage_code="PERIOD_CLOSE",
                        ci_key="finance-service",
                        stage_status="SUCCEEDED",
                        message=f"Period {period_key} closed cleanly.",
                        extra_ids=ids_ctx,
                    )

                    rep_resp = client.post(
                        f"{settings.analytics_service_url.rstrip('/')}/reports/financial/{period_key}",
                        headers=inject_trace_headers(),
                    )
                    rep_resp.raise_for_status()
                    rep_data = rep_resp.json()
                    report_process_stage(
                        process_code="RECORD_TO_REPORT",
                        transaction_key=tx_key,
                        stage_code="FINANCIAL_REPORTING",
                        ci_key="analytics-service",
                        stage_status="SUCCEEDED",
                        transaction_status="COMPLETED",
                        message=f"Financial snapshot {rep_data['snapshot_id']} published.",
                        extra_ids=ids_ctx,
                    )
                    summary = {
                        "transaction_key": tx_key,
                        "period_key": period_key,
                        "close": close_data,
                        "report": rep_data,
                        "trace_id": trace_id,
                    }

                elif job_code == "outbox_sweep":
                    flushed: dict[str, Any] = {}
                    for svc, base_url in (("api-gateway", settings.api_gateway_url),):
                        try:
                            r = client.post(
                                f"{base_url.rstrip('/')}/outbox/flush",
                                headers=inject_trace_headers(),
                                timeout=2.5,
                            )
                            flushed[svc] = (
                                r.json() if r.status_code == 200 else {"http": r.status_code}
                            )
                        except httpx.HTTPError as exc:
                            flushed[svc] = {"error": type(exc).__name__}
                    summary = {"flushed": flushed}

                elif job_code == "inventory_reorder_scan":
                    skus_resp = client.get(
                        f"{settings.inventory_service_url.rstrip('/')}/skus",
                        headers=inject_trace_headers(),
                    )
                    skus_resp.raise_for_status()
                    low = [s for s in skus_resp.json() if s["available_qty"] < 100]
                    summary = {"total_skus": len(skus_resp.json()), "low_stock_skus": low}

            run.status = "SUCCEEDED"
            run.completed_at = _utc_now()
            run.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            run.summary_json = summary
            db.commit()
            _mirror_job_run(defn, run)
            return {
                "job_run_id": run.job_run_id,
                "job_code": run.job_code,
                "status": run.status,
                "duration_ms": run.duration_ms,
                "summary": summary,
            }
        except ServiceError:
            raise
        except Exception as exc:
            run.status = "FAILED"
            run.completed_at = _utc_now()
            run.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            run.error_message = str(exc)
            db.commit()
            _mirror_job_run(defn, run)
            raise ServiceError(
                status_code=503,
                code="JOB_EXECUTION_FAILED",
                message=f"Scheduled job '{job_code}' failed: {exc}",
            ) from exc
