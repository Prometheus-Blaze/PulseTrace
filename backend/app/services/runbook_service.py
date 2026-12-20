"""Safe, allowlisted runbook execution engine with explicit approval enforcement."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics, detect_service_anomalies
from analytics.rca import analyze_incident_rca
from backend.app.db.models import (
    AuditEvent,
    FaultInjection,
    Incident,
    IntegrationMessageRecord,
    RunbookDocument,
    RunbookExecution,
)
from backend.app.services.incident_service import correlate_anomalies_to_incidents
from backend.app.services.simulation_service import deactivate_fault, reset_all_faults

ALLOWLISTED_RUNBOOK_ACTIONS: dict[str, dict[str, Any]] = {
    "CHECK_SERVICE_HEALTH": {
        "label": "Inspect Live Service Telemetry",
        "mutating": False,
        "description": "Reads rolling p50/p95/error_rate telemetry for the target service.",
    },
    "CHECK_INTEGRATION_DLQ": {
        "label": "Inspect Integration Dead-Letter Queue",
        "mutating": False,
        "description": "Summarizes recent DLQ and failed asynchronous messages.",
    },
    "RUN_ANOMALY_DETECTION": {
        "label": "Execute Multi-Signal Anomaly Detector",
        "mutating": True,
        "description": "Runs anomaly detector and updates alert/incident correlation.",
    },
    "REANALYZE_INCIDENT_RCA": {
        "label": "Re-compute Incident RCA",
        "mutating": True,
        "description": "Re-runs multi-signal root-cause ranking on linked incident.",
    },
    "CLEAR_SERVICE_FAULTS": {
        "label": "Clear Sandbox Faults on Target Service",
        "mutating": True,
        "description": "Deactivates active local-sandbox faults targeting target_service.",
    },
    "EMERGENCY_RESET_ALL_FAULTS": {
        "label": "Emergency Reset All Sandbox Faults",
        "mutating": True,
        "description": "Deactivates every active local-sandbox fault injection.",
    },
}


def validate_runbook_steps(steps: list[dict[str, Any]]) -> None:
    if not steps:
        raise HTTPException(
            status_code=422, detail="Runbook must define at least one allowlisted step."
        )
    for idx, step in enumerate(steps, start=1):
        code = str(step.get("action_code", "")).strip()
        if code not in ALLOWLISTED_RUNBOOK_ACTIONS:
            raise HTTPException(
                status_code=422,
                detail=f"Step {idx} uses unsupported or unsafe action_code '{code}'. "
                f"Allowed actions: {sorted(ALLOWLISTED_RUNBOOK_ACTIONS.keys())}",
            )


def _execute_single_action(
    db: Session,
    org_id: int,
    *,
    action_code: str,
    target_service: str | None,
    incident_key: str | None,
) -> dict[str, Any]:
    if action_code == "CHECK_SERVICE_HEALTH":
        m = compute_telemetry_metrics(db, org_id, window_minutes=5, service_name=target_service)
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {
                "service": target_service or "all",
                "total_spans": m["total_spans"],
                "p95_ms": m["p95_ms"],
                "error_rate": m["error_rate"],
            },
        }

    if action_code == "CHECK_INTEGRATION_DLQ":
        dlqs = db.scalars(
            select(IntegrationMessageRecord).where(
                IntegrationMessageRecord.organization_id == org_id,
                IntegrationMessageRecord.status.in_(["DLQ", "FAILED"]),
            )
        ).all()
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {
                "dlq_failed_count": len(dlqs),
                "message_ids": [d.message_id for d in dlqs[:10]],
            },
        }

    if action_code == "RUN_ANOMALY_DETECTION":
        anomalies = detect_service_anomalies(db, org_id, recent_minutes=5)
        alerts_out, inc_keys = correlate_anomalies_to_incidents(db, org_id, anomalies)
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {
                "anomalies_detected": len(anomalies),
                "alerts_touched": len(alerts_out),
                "incident_keys": inc_keys,
            },
        }

    if action_code == "REANALYZE_INCIDENT_RCA":
        inc: Incident | None = None
        if incident_key:
            inc = db.scalar(
                select(Incident).where(
                    Incident.organization_id == org_id,
                    Incident.incident_key == incident_key,
                )
            )
        if inc is None and target_service:
            inc = db.scalar(
                select(Incident)
                .where(
                    Incident.organization_id == org_id,
                    Incident.affected_service == target_service,
                )
                .order_by(desc(Incident.created_at))
            )
        if inc is None:
            return {
                "action_code": action_code,
                "status": "SKIPPED",
                "output": {"reason": "No matching incident found to reanalyze."},
            }
        rca = analyze_incident_rca(db, org_id, affected_service=inc.affected_service)
        inc.rca_summary_json = rca
        db.commit()
        top_svc = rca["suspected_causes"][0]["service"] if rca.get("suspected_causes") else None
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {"incident_key": inc.incident_key, "top_candidate": top_svc},
        }

    if action_code == "CLEAR_SERVICE_FAULTS":
        if not target_service:
            cleared = reset_all_faults(db, org_id)
            return {
                "action_code": action_code,
                "status": "OK",
                "output": {"cleared_faults": cleared, "scope": "all"},
            }
        active = db.scalars(
            select(FaultInjection).where(
                FaultInjection.organization_id == org_id,
                FaultInjection.target_service == target_service,
                FaultInjection.active.is_(True),
            )
        ).all()
        cleared_ids: list[str] = []
        for f in active:
            deactivate_fault(db, org_id, f.fault_id)
            cleared_ids.append(f.fault_id)
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {"target_service": target_service, "cleared_fault_ids": cleared_ids},
        }

    if action_code == "EMERGENCY_RESET_ALL_FAULTS":
        cleared = reset_all_faults(db, org_id)
        return {
            "action_code": action_code,
            "status": "OK",
            "output": {"cleared_faults": cleared},
        }

    raise HTTPException(status_code=422, detail=f"Blocked non-allowlisted action: {action_code}")


def run_allowlisted_steps(
    db: Session,
    org_id: int,
    *,
    doc: RunbookDocument,
    execution: RunbookExecution,
    actor_email: str,
) -> RunbookExecution:
    validate_runbook_steps(doc.steps_json)
    results: list[dict[str, Any]] = []
    for step in doc.steps_json:
        res = _execute_single_action(
            db,
            org_id,
            action_code=str(step["action_code"]),
            target_service=doc.target_service,
            incident_key=execution.incident_key,
        )
        results.append(res)

    execution.status = "Completed"
    execution.step_results_json = results
    execution.completed_at = datetime.now(UTC)
    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_type="user",
            actor_id=actor_email,
            action="RUNBOOK_EXECUTED",
            resource_type="runbook",
            resource_id=doc.runbook_key,
            details_json={
                "execution_key": execution.execution_key,
                "incident_key": execution.incident_key,
                "steps": len(results),
            },
        )
    )
    db.commit()
    db.refresh(execution)
    return execution


def initiate_runbook_execution(
    db: Session,
    org_id: int,
    *,
    doc: RunbookDocument,
    requested_by: str,
    incident_key: str | None = None,
) -> RunbookExecution:
    validate_runbook_steps(doc.steps_json)
    exec_key = f"RBE-{datetime.now(UTC).strftime('%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    row = RunbookExecution(
        organization_id=org_id,
        execution_key=exec_key,
        runbook_key=doc.runbook_key,
        incident_key=incident_key,
        status="PendingApproval" if doc.requires_approval else "Running",
        requested_by=requested_by,
        approved_by=None if doc.requires_approval else requested_by,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    if doc.requires_approval:
        db.add(
            AuditEvent(
                organization_id=org_id,
                actor_type="user",
                actor_id=requested_by,
                action="RUNBOOK_APPROVAL_REQUESTED",
                resource_type="runbook",
                resource_id=doc.runbook_key,
                details_json={"execution_key": exec_key, "incident_key": incident_key},
            )
        )
        db.commit()
        return row

    return run_allowlisted_steps(db, org_id, doc=doc, execution=row, actor_email=requested_by)
