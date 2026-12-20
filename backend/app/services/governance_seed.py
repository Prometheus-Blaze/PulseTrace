"""Idempotent Northstar Industrial Group seeds for Problems, Changes, Runbooks, and SLOs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    ChangeRequest,
    Organization,
    ProblemRecord,
    RunbookDocument,
    SLODefinition,
)


def seed_governance_baseline(db: Session, org: Organization) -> None:
    """Populate baseline governance records idempotently without overwriting edits."""
    now = datetime.now(UTC)

    problems = [
        {
            "problem_key": "PRB-0001",
            "title": "Recurring Payment Database Lock & Slow-Query Contention",
            "description": (
                "Periodic index scan stalls on payment_authorizations cause cascading tail latency "
                "across Order-to-Cash checkout flows."
            ),
            "status": "KnownError",
            "root_cause_summary": (
                "Unindexed query path on settlement reconciliation lookup during burst traffic."
            ),
            "known_error_ref": "KE-PAY-004",
            "workaround": (
                "Deactivate active DB latency faults or apply temporary connection throttling."
            ),
            "corrective_action": (
                "Deploy composite index on (order_id, created_at) and tune pool timeout."
            ),
            "owner_team": "payments-eng",
            "assignee": "dba@northstar.example",
            "affected_services_json": ["payment-service", "northstar-erp-db", "order-service"],
            "affected_processes_json": ["ORDER_TO_CASH"],
        },
        {
            "problem_key": "PRB-0002",
            "title": "Integration Gateway Outbox Relay DLQ Escalation",
            "description": (
                "Downstream webhook timeouts trigger max-retry exhaustion into dead-letter queue."
            ),
            "status": "Open",
            "root_cause_summary": (
                "Transient supplier/finance webhook stalls coincide with tight relay backoff."
            ),
            "known_error_ref": "KE-INT-011",
            "workaround": (
                "Run integration DLQ triage runbook and replay verified dead-letter messages."
            ),
            "corrective_action": (
                "Implement jittered exponential backoff and circuit breaking per endpoint."
            ),
            "owner_team": "integration-team",
            "assignee": "integration@northstar.example",
            "affected_services_json": [
                "integration-gateway",
                "finance-service",
                "procurement-service",
            ],
            "affected_processes_json": ["PROCURE_TO_PAY", "ORDER_TO_CASH"],
        },
    ]
    for item in problems:
        existing = db.scalar(
            select(ProblemRecord).where(
                ProblemRecord.organization_id == org.id,
                ProblemRecord.problem_key == item["problem_key"],
            )
        )
        if existing is None:
            db.add(ProblemRecord(organization_id=org.id, **item))

    changes = [
        {
            "change_key": "CHG-0001",
            "title": "Payment Service Connection Pool & Timeout Calibration v2.4.1",
            "description": (
                "Standardizes payment DB statement timeout to 1500ms and bounds pool retries."
            ),
            "category": "Normal",
            "risk_level": "Medium",
            "status": "Deployed",
            "target_service": "payment-service",
            "owner_email": "appowner@northstar.example",
            "approver_email": "changemgr@northstar.example",
            "implementation_plan": "Roll updated pool environment config across payment workers.",
            "validation_plan": "Verify p95 < 120ms and zero timeout spikes across 5m baseline.",
            "rollback_plan": "Revert config revision and reload payment workers.",
            "scheduled_start": now - timedelta(hours=8),
            "scheduled_end": now - timedelta(hours=7, minutes=30),
            "deployed_at": now - timedelta(hours=7, minutes=45),
        },
        {
            "change_key": "CHG-0002",
            "title": "Order Management Idempotency Cache Window Adjustment",
            "description": "Extends idempotency retention TTL for burst B2B checkout retries.",
            "category": "Standard",
            "risk_level": "Low",
            "status": "Approved",
            "target_service": "order-service",
            "owner_email": "appowner@northstar.example",
            "approver_email": "changemgr@northstar.example",
            "implementation_plan": "Update idempotency expiry window from 15m to 60m.",
            "validation_plan": "Confirm duplicate order replay test passes cleanly.",
            "rollback_plan": "Restore 15m TTL config flag.",
            "scheduled_start": now + timedelta(hours=2),
            "scheduled_end": now + timedelta(hours=3),
        },
    ]
    for chg in changes:
        existing = db.scalar(
            select(ChangeRequest).where(
                ChangeRequest.organization_id == org.id,
                ChangeRequest.change_key == chg["change_key"],
            )
        )
        if existing is None:
            db.add(ChangeRequest(organization_id=org.id, **chg))

    runbooks = [
        {
            "runbook_key": "RBK-0001",
            "title": "Payment Service DB Degradation Recovery & Verification",
            "category": "IncidentResponse",
            "version": "1.2.0",
            "risk_level": "Medium",
            "requires_approval": True,
            "owner_team": "payments-eng",
            "target_service": "payment-service",
            "prerequisites_json": [
                "Active incident linked to payment-service or northstar-erp-db",
                "Local sandbox isolation confirmed (environment_tag=local-sandbox)",
            ],
            "steps_json": [
                {
                    "step": 1,
                    "action_code": "CHECK_SERVICE_HEALTH",
                    "description": "Capture current telemetry p95 & error rate for target service.",
                },
                {
                    "step": 2,
                    "action_code": "CLEAR_SERVICE_FAULTS",
                    "description": "Deactivate active local-sandbox faults on target service.",
                },
                {
                    "step": 3,
                    "action_code": "REANALYZE_INCIDENT_RCA",
                    "description": "Refresh incident RCA findings after clearing degradation.",
                },
            ],
            "expected_outcome": "Payment DB latency faults cleared and incident evidence updated.",
        },
        {
            "runbook_key": "RBK-0002",
            "title": "Integration Gateway DLQ Triage & Anomaly Sweep",
            "category": "Diagnostics",
            "version": "1.0.0",
            "risk_level": "Low",
            "requires_approval": False,
            "owner_team": "integration-team",
            "target_service": "integration-gateway",
            "prerequisites_json": ["Read access to integration message history"],
            "steps_json": [
                {
                    "step": 1,
                    "action_code": "CHECK_INTEGRATION_DLQ",
                    "description": "Inspect dead-letter and failed outbox records.",
                },
                {
                    "step": 2,
                    "action_code": "RUN_ANOMALY_DETECTION",
                    "description": "Correlate any integration anomalies into incident queue.",
                },
            ],
            "expected_outcome": "DLQ root counts summarized and correlated with open alerts.",
        },
        {
            "runbook_key": "RBK-0003",
            "title": "Emergency Global Sandbox Fault Reset",
            "category": "EmergencyRecovery",
            "version": "1.1.0",
            "risk_level": "High",
            "requires_approval": True,
            "owner_team": "platform-sre",
            "target_service": None,
            "prerequisites_json": ["Authorized SRE or Incident Commander approval"],
            "steps_json": [
                {
                    "step": 1,
                    "action_code": "EMERGENCY_RESET_ALL_FAULTS",
                    "description": "Deactivate all active sandbox fault injections.",
                },
                {
                    "step": 2,
                    "action_code": "RUN_ANOMALY_DETECTION",
                    "description": "Re-evaluate baseline telemetry after emergency clear.",
                },
            ],
            "expected_outcome": "Zero active faults remaining in local sandbox.",
        },
    ]
    for rbk in runbooks:
        existing = db.scalar(
            select(RunbookDocument).where(
                RunbookDocument.organization_id == org.id,
                RunbookDocument.runbook_key == rbk["runbook_key"],
            )
        )
        if existing is None:
            db.add(RunbookDocument(organization_id=org.id, **rbk))

    slos = [
        {
            "slo_key": "SLO-AVAIL-ORDER",
            "name": "Order Management Service Availability (SLO)",
            "objective_type": "SLO",
            "target_service": "order-service",
            "process_code": None,
            "metric_name": "availability_pct",
            "target_value": 99.5,
            "window_days": 30,
        },
        {
            "slo_key": "SLO-AVAIL-PAY",
            "name": "Payment Service Availability (SLO)",
            "objective_type": "SLO",
            "target_service": "payment-service",
            "process_code": None,
            "metric_name": "availability_pct",
            "target_value": 99.9,
            "window_days": 30,
        },
        {
            "slo_key": "SLO-LAT-PAY",
            "name": "Payment Service p95 Latency Budget (SLO)",
            "objective_type": "SLO",
            "target_service": "payment-service",
            "process_code": None,
            "metric_name": "p95_latency_ms",
            "target_value": 350.0,
            "window_days": 30,
        },
        {
            "slo_key": "SLA-INC-ACK",
            "name": "Contractual Incident Acknowledgement MTTA Target (SLA)",
            "objective_type": "SLA",
            "target_service": None,
            "process_code": None,
            "metric_name": "mtta_seconds",
            "target_value": 300.0,
            "window_days": 30,
        },
        {
            "slo_key": "SLA-INC-RES",
            "name": "Contractual Incident Resolution MTTR Target (SLA)",
            "objective_type": "SLA",
            "target_service": None,
            "process_code": None,
            "metric_name": "mttr_seconds",
            "target_value": 1800.0,
            "window_days": 30,
        },
        {
            "slo_key": "SLA-PROC-O2C",
            "name": "Order-to-Cash End-to-End Completion Rate (SLA)",
            "objective_type": "SLA",
            "target_service": None,
            "process_code": "ORDER_TO_CASH",
            "metric_name": "process_completion_pct",
            "target_value": 98.0,
            "window_days": 30,
        },
        {
            "slo_key": "SLO-INT-DEL",
            "name": "Integration Message Delivery Success Rate (SLO)",
            "objective_type": "SLO",
            "target_service": "integration-gateway",
            "process_code": None,
            "metric_name": "integration_success_pct",
            "target_value": 99.0,
            "window_days": 30,
        },
        {
            "slo_key": "SLO-JOB-EXEC",
            "name": "Scheduled Batch Job Execution Reliability (SLO)",
            "objective_type": "SLO",
            "target_service": "job-scheduler",
            "process_code": None,
            "metric_name": "job_success_pct",
            "target_value": 99.0,
            "window_days": 30,
        },
    ]
    for slo in slos:
        existing = db.scalar(
            select(SLODefinition).where(
                SLODefinition.organization_id == org.id,
                SLODefinition.slo_key == slo["slo_key"],
            )
        )
        if existing is None:
            db.add(SLODefinition(organization_id=org.id, **slo))
