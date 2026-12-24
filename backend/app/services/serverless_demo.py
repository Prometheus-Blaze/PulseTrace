"""Serverless-safe burst workload generator for Vercel Hobby free-tier deployments.

When `SERVERLESS_DEMO_MODE=true` (and no external 13-container Docker mesh is attached),
this module executes bounded, deterministic Northstar Order-to-Cash transactions and
correlated telemetry spans directly into PostgreSQL so auth, RBAC, CMDB, processes,
observability, anomaly detection, RCA, PulseQL, and experiment evaluation remain live
at $0/mo without spawning background threads or faking external HTTP microservices.
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    BusinessProcess,
    FaultInjection,
    IntegrationMessageRecord,
    ProcessStageEvent,
    ProcessTransaction,
    ScheduledJobRun,
    SimulationRun,
    TelemetrySpan,
)

_CUSTOMERS = [
    "CUST-APEX-MFG",
    "CUST-BOREAL-ENG",
    "CUST-HELIX-AUTO",
    "CUST-KESTREL-IND",
    "CUST-ORION-ROBOTICS",
]

_O2C_STAGES = [
    ("ORDER_VALIDATION", "order-service", 24.0),
    ("INVENTORY_RESERVATION", "inventory-service", 31.0),
    ("PAYMENT_AUTH_CAPTURE", "payment-service", 58.0),
    ("WAREHOUSE_FULFILMENT", "warehouse-service", 42.0),
    ("INVOICE_AND_RECONCILIATION", "finance-service", 29.0),
]


def run_serverless_demo_burst(
    db: Session,
    organization_id: int,
    run: SimulationRun,
    *,
    count: int = 8,
) -> dict[str, Any]:
    """Generate `count` realistic O2C transactions & spans honoring active DB fault rows."""
    rng = random.Random(int(run.random_seed) + hash(run.run_key) % 10000)
    now = datetime.now(UTC)

    proc = db.scalar(
        select(BusinessProcess).where(
            BusinessProcess.organization_id == organization_id,
            BusinessProcess.code == "ORDER_TO_CASH",
        )
    )
    if proc is None:
        return {
            "generated": 0,
            "succeeded": 0,
            "failed": 0,
            "avg_latency_ms": 0.0,
            "last_error": "ORDER_TO_CASH process missing; seed database first.",
            "execution_mode": "serverless_burst_demo",
        }

    active_faults = db.scalars(
        select(FaultInjection).where(
            FaultInjection.organization_id == organization_id,
            FaultInjection.active.is_(True),
        )
    ).all()
    faults_by_svc: dict[str, list[FaultInjection]] = {}
    for f in active_faults:
        exp = f.expires_at.replace(tzinfo=UTC) if f.expires_at.tzinfo is None else f.expires_at
        if exp > now:
            faults_by_svc.setdefault(f.target_service, []).append(f)

    succeeded = 0
    failed = 0
    latencies: list[float] = []
    last_error: str | None = None

    for idx in range(1, max(1, min(count, 20)) + 1):
        started = now - timedelta(seconds=(count - idx) * 2)
        trace_id = uuid.uuid4().hex
        root_span_id = uuid.uuid4().hex[:16]
        order_id = f"ORD-{run.run_key[-6:]}-{idx:04d}"
        tx_key = order_id
        amount_cents = int(
            round(rng.uniform(float(run.min_amount), float(run.max_amount)) * 100)
        )
        customer = rng.choice(_CUSTOMERS)
        tx_failed = False
        tx_reason: str | None = None
        total_ms = 0.0

        tx = ProcessTransaction(
            organization_id=organization_id,
            process_id=proc.id,
            transaction_key=tx_key,
            order_id=order_id,
            invoice_id=f"INV-{run.run_key[-6:]}-{idx:04d}",
            payment_id=f"PAY-{run.run_key[-6:]}-{idx:04d}",
            shipment_id=f"SHP-{run.run_key[-6:]}-{idx:04d}",
            integration_message_id=f"MSG-{run.run_key[-6:]}-{idx:04d}",
            trace_id=trace_id,
            customer_ref=customer,
            currency="USD",
            amount_cents=amount_cents,
            status="IN_PROGRESS",
            current_stage_code="ORDER_VALIDATION",
            started_at=started,
            updated_at=started,
        )
        db.add(tx)
        db.flush()

        for step_idx, (stage_code, svc, base_ms) in enumerate(_O2C_STAGES):
            span_id = uuid.uuid4().hex[:16]
            dur_ms = round(base_ms * rng.uniform(0.82, 1.25), 2)
            status_code = "OK"
            attrs: dict[str, Any] = {
                "order.id": order_id,
                "execution.mode": "serverless_burst_demo",
            }
            for flt in faults_by_svc.get(svc, []):
                ft = flt.fault_type
                if ft in {"db_operation_delay", "latency", "warehouse_delay", "pool_exhaustion"}:
                    delay_ms = max(250.0, float(flt.intensity))
                    dur_ms = round(dur_ms + delay_ms, 2)
                    attrs["db.fault_delay_ms"] = delay_ms
                    attrs["fault.type"] = ft
                elif ft in {
                    "http_error_rate",
                    "http_5xx",
                    "service_unavailable",
                    "payment_failure",
                    "inventory_failure",
                    "finance_posting_failure",
                    "request_timeout",
                }:
                    prob = (
                        1.0
                        if ft != "http_error_rate"
                        else min(1.0, max(0.0, float(flt.intensity)))
                    )
                    if rng.random() < prob:
                        status_code = "ERROR"
                        tx_failed = True
                        tx_reason = f"Injected serverless demo fault '{ft}' on {svc}"
                        last_error = tx_reason
                        attrs["fault.type"] = ft

            stage_ts = started + timedelta(milliseconds=step_idx * 35)
            db.add(
                TelemetrySpan(
                    organization_id=organization_id,
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=root_span_id,
                    service_name=svc,
                    operation_name=f"O2C {stage_code}",
                    status_code=status_code,
                    duration_ms=dur_ms,
                    attributes_json=attrs,
                    started_at=stage_ts,
                )
            )
            db.add(
                ProcessStageEvent(
                    transaction_id=tx.id,
                    stage_code=stage_code,
                    ci_key=svc,
                    status="FAILED" if status_code == "ERROR" else "OK",
                    trace_id=trace_id,
                    span_id=span_id,
                    duration_ms=dur_ms,
                    message=(
                        tx_reason
                        if status_code == "ERROR" and tx_reason
                        else f"{stage_code} completed"
                    ),
                    payload_json={"execution_mode": "serverless_burst_demo"},
                    occurred_at=stage_ts,
                )
            )
            total_ms += dur_ms
            tx.current_stage_code = stage_code
            if tx_failed:
                break

        gw_attrs: dict[str, Any] = {"order.id": order_id, "execution.mode": "serverless_burst_demo"}
        db.add(
            TelemetrySpan(
                organization_id=organization_id,
                trace_id=trace_id,
                span_id=root_span_id,
                parent_span_id=None,
                service_name="api-gateway",
                operation_name="POST /orders",
                status_code="ERROR" if tx_failed else "OK",
                duration_ms=round(total_ms + 8.0, 2),
                attributes_json=gw_attrs,
                started_at=started,
            )
        )
        tx.status = "FAILED" if tx_failed else "COMPLETED"
        tx.failure_reason = tx_reason
        tx.completed_at = started + timedelta(milliseconds=int(total_ms + 8.0))
        tx.updated_at = tx.completed_at

        db.add(
            IntegrationMessageRecord(
                organization_id=organization_id,
                message_id=tx.integration_message_id or f"MSG-{uuid.uuid4().hex[:8]}",
                correlation_id=order_id,
                trace_id=trace_id,
                source_service="order-service",
                target_service="integration-gateway",
                event_type="order.failed" if tx_failed else "order.completed",
                business_key=order_id,
                status="DLQ" if tx_failed else "DELIVERED",
                attempt_count=3 if tx_failed else 1,
                last_error=tx_reason,
                payload_json={"order_id": order_id, "execution_mode": "serverless_burst_demo"},
            )
        )

        latencies.append(round(total_ms + 8.0, 2))
        if tx_failed:
            failed += 1
        else:
            succeeded += 1

    db.add(
        ScheduledJobRun(
            organization_id=organization_id,
            job_run_id=f"JOB-{run.run_key[-6:]}-{uuid.uuid4().hex[:4].upper()}",
            job_code="O2C_RECONCILIATION_BURST",
            job_name="Order-to-Cash Reconciliation (Serverless Demo)",
            status="PARTIAL" if failed else "COMPLETED",
            scheduled_for=now,
            started_at=now,
            completed_at=now + timedelta(milliseconds=int(sum(latencies))),
            duration_ms=round(sum(latencies), 2),
            retry_count=0,
            summary_json={"succeeded": succeeded, "failed": failed},
            error_message=last_error,
        )
    )
    db.commit()

    return {
        "generated": len(latencies),
        "succeeded": succeeded,
        "failed": failed,
        "avg_latency_ms": round(sum(latencies) / max(len(latencies), 1), 2),
        "last_error": last_error,
        "execution_mode": "serverless_burst_demo",
    }
