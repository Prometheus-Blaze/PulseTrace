"""Incident lifecycle, alert-to-incident conversion, evidence, and timeline service."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import upsert_alert_from_anomaly
from analytics.rca import analyze_incident_rca
from backend.app.db.models import (
    Alert,
    AuditEvent,
    Incident,
    IncidentComment,
    IncidentEvidence,
    IncidentTimelineEvent,
)

INCIDENT_LIFECYCLE_STATES = [
    "New",
    "Acknowledged",
    "Triaged",
    "Assigned",
    "Investigating",
    "Mitigating",
    "Monitoring",
    "Resolved",
    "Closed",
]

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "New": {"Acknowledged", "Triaged", "Assigned", "Investigating", "Closed"},
    "Acknowledged": {"Triaged", "Assigned", "Investigating", "Mitigating", "Resolved"},
    "Triaged": {"Assigned", "Investigating", "Mitigating", "Resolved"},
    "Assigned": {"Investigating", "Mitigating", "Monitoring", "Resolved"},
    "Investigating": {"Mitigating", "Monitoring", "Resolved"},
    "Mitigating": {"Monitoring", "Resolved", "Investigating"},
    "Monitoring": {"Resolved", "Investigating", "Mitigating"},
    "Resolved": {"Closed", "Investigating"},
    "Closed": {"Investigating"},
}

SERVICE_TEAM_ROUTING: dict[str, str] = {
    "payment-service": "TEAM-PAY-OPS",
    "order-service": "TEAM-COM-ENG",
    "inventory-service": "TEAM-SUP-ENG",
    "warehouse-service": "TEAM-SUP-ENG",
    "finance-service": "TEAM-FIN-SYS",
    "api-gateway": "TEAM-PLT-SRE",
    "integration-gateway": "TEAM-INT-OPS",
    "manufacturing-service": "TEAM-MFG-SYS",
    "procurement-service": "TEAM-SUP-ENG",
    "customer-portal": "TEAM-COM-ENG",
    "notification-service": "TEAM-PLT-SRE",
    "job-scheduler": "TEAM-PLT-SRE",
    "analytics-service": "TEAM-FIN-SYS",
}


def _record_audit(
    db: Session,
    organization_id: int,
    *,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any],
) -> None:
    db.add(
        AuditEvent(
            organization_id=organization_id,
            actor_type="user",
            actor_id=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details_json=details,
        )
    )


def create_incident(
    db: Session,
    organization_id: int,
    *,
    title: str,
    description: str,
    severity: str,
    priority: str,
    affected_service: str,
    actor: str = "system@northstar.sim",
    run_rca: bool = True,
) -> Incident:
    existing_count = len(
        db.scalars(select(Incident.id).where(Incident.organization_id == organization_id)).all()
    )
    inc_key = f"INC-{existing_count + 1:04d}"
    rca = (
        analyze_incident_rca(db, organization_id, affected_service=affected_service)
        if run_rca
        else None
    )
    affected_services = (
        rca["affected_services"] if rca and rca.get("affected_services") else [affected_service]
    )
    affected_processes = rca["affected_processes"] if rca else []
    assigned_team = SERVICE_TEAM_ROUTING.get(affected_service, "TEAM-PLT-SRE")

    inc = Incident(
        organization_id=organization_id,
        incident_key=inc_key,
        title=title,
        description=description,
        severity=severity,
        priority=priority,
        status="New",
        affected_service=affected_service,
        affected_services_json=affected_services,
        affected_processes_json=affected_processes,
        assigned_team=assigned_team,
        rca_summary_json=rca,
    )
    db.add(inc)
    db.flush()

    db.add(
        IncidentTimelineEvent(
            incident_id=inc.id,
            event_type="CREATED",
            actor=actor,
            to_status="New",
            summary=f"Incident {inc_key} created for {affected_service} ({severity}/{priority}).",
            details_json={"affected_processes": affected_processes},
        )
    )
    if rca:
        for cand in rca.get("suspected_causes", [])[:3]:
            db.add(
                IncidentEvidence(
                    incident_id=inc.id,
                    evidence_type="rca_candidate",
                    source_service=cand["service"],
                    reference_id=f"rank-{cand['rank']}",
                    summary=(
                        f"Rank #{cand['rank']}: {cand['summary']} "
                        f"(score {cand['confidence_score']})"
                    ),
                    data_json=cand,
                )
            )
        for tid in rca.get("sample_trace_ids", [])[:3]:
            db.add(
                IncidentEvidence(
                    incident_id=inc.id,
                    evidence_type="trace",
                    source_service=affected_service,
                    reference_id=tid,
                    summary=f"Anomalous distributed trace {tid[:16]}...",
                    data_json={"trace_id": tid},
                )
            )
        for tx_key in rca.get("affected_transactions", [])[:5]:
            db.add(
                IncidentEvidence(
                    incident_id=inc.id,
                    evidence_type="affected_transaction",
                    source_service=affected_service,
                    reference_id=tx_key,
                    summary=f"Impacted business transaction {tx_key}",
                    data_json={"transaction_key": tx_key},
                )
            )

    _record_audit(
        db,
        organization_id,
        actor=actor,
        action="INCIDENT_CREATED",
        resource_type="incident",
        resource_id=inc_key,
        details={"affected_service": affected_service, "severity": severity, "priority": priority},
    )
    db.commit()
    db.refresh(inc)
    return inc


def ensure_incident_for_alert(
    db: Session,
    organization_id: int,
    alert: Alert,
    *,
    actor: str = "pulsetrace-detector@northstar.sim",
) -> tuple[Incident, bool]:
    """Attach alert to an active incident on the same service or create a new one."""
    if alert.incident_id is not None:
        inc = db.get(Incident, alert.incident_id)
        if inc is not None:
            return inc, False

    existing_inc = db.scalar(
        select(Incident)
        .where(
            Incident.organization_id == organization_id,
            Incident.affected_service == alert.source_service,
            Incident.status.notin_(["Resolved", "Closed"]),
        )
        .order_by(desc(Incident.created_at))
    )
    if existing_inc is None:
        # Also correlate upstream cascade alerts (e.g. api-gateway) into an open downstream incident
        open_incs = db.scalars(
            select(Incident)
            .where(
                Incident.organization_id == organization_id,
                Incident.status.notin_(["Resolved", "Closed"]),
            )
            .order_by(desc(Incident.created_at))
        ).all()
        for candidate_inc in open_incs:
            if alert.source_service in (candidate_inc.affected_services_json or []):
                existing_inc = candidate_inc
                break

    if existing_inc is not None:
        alert.incident_id = existing_inc.id
        rca = analyze_incident_rca(
            db, organization_id, affected_service=existing_inc.affected_service
        )
        existing_inc.rca_summary_json = rca
        existing_inc.affected_services_json = rca.get(
            "affected_services", [existing_inc.affected_service]
        )
        existing_inc.affected_processes_json = rca.get("affected_processes", [])
        db.add(
            IncidentTimelineEvent(
                incident_id=existing_inc.id,
                event_type="ALERT_LINKED",
                actor=actor,
                summary=f"Correlated alert {alert.alert_key}: {alert.title}",
                details_json={"alert_key": alert.alert_key, "metric": alert.metric_name},
            )
        )
        db.commit()
        db.refresh(existing_inc)
        return existing_inc, False

    priority = "P1" if alert.severity == "critical" else "P2"
    inc = create_incident(
        db,
        organization_id,
        title=alert.title,
        description=(
            f"Automatically opened from alert {alert.alert_key} "
            f"({alert.metric_name}: observed {alert.observed_value} "
            f"vs threshold {alert.threshold_value})."
        ),
        severity=alert.severity,
        priority=priority,
        affected_service=alert.source_service,
        actor=actor,
        run_rca=True,
    )
    alert.incident_id = inc.id
    db.add(
        IncidentEvidence(
            incident_id=inc.id,
            evidence_type="metric_anomaly",
            source_service=alert.source_service,
            reference_id=alert.alert_key,
            summary=(
                f"{alert.metric_name} = {alert.observed_value} (threshold {alert.threshold_value})"
            ),
            data_json=alert.evidence_json,
        )
    )
    db.commit()
    db.refresh(inc)
    return inc, True


def transition_incident(
    db: Session,
    organization_id: int,
    incident_key: str,
    *,
    to_status: str,
    actor: str = "sre@northstar.sim",
    assigned_team: str | None = None,
    assigned_to: str | None = None,
    note: str | None = None,
    resolution_summary: str | None = None,
) -> Incident:
    if to_status not in INCIDENT_LIFECYCLE_STATES:
        raise HTTPException(status_code=422, detail=f"Invalid incident status: {to_status}")

    inc = db.scalar(
        select(Incident).where(
            Incident.organization_id == organization_id,
            Incident.incident_key == incident_key,
        )
    )
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_key} not found.")

    if to_status != inc.status and to_status not in ALLOWED_TRANSITIONS.get(inc.status, set()):
        raise HTTPException(
            status_code=422,
            detail=f"Transition from {inc.status} to {to_status} is not permitted.",
        )

    now = datetime.now(UTC)
    prev_status = inc.status
    inc.status = to_status
    if assigned_team is not None:
        inc.assigned_team = assigned_team
    if assigned_to is not None:
        inc.assigned_to = assigned_to
    if resolution_summary is not None:
        inc.resolution_summary = resolution_summary

    if to_status == "Acknowledged" and inc.acknowledged_at is None:
        inc.acknowledged_at = now
    elif to_status == "Resolved":
        inc.resolved_at = now
        # Resolve linked open alerts
        linked_alerts = db.scalars(select(Alert).where(Alert.incident_id == inc.id)).all()
        for al in linked_alerts:
            al.status = "resolved"
            al.resolved_at = now
    elif to_status == "Closed":
        inc.closed_at = now

    summary = note or f"Status transitioned from {prev_status} to {to_status}."
    db.add(
        IncidentTimelineEvent(
            incident_id=inc.id,
            event_type="STATUS_CHANGE",
            actor=actor,
            from_status=prev_status,
            to_status=to_status,
            summary=summary,
            details_json={"assigned_team": inc.assigned_team, "assigned_to": inc.assigned_to},
        )
    )
    _record_audit(
        db,
        organization_id,
        actor=actor,
        action="INCIDENT_STATUS_CHANGED",
        resource_type="incident",
        resource_id=inc.incident_key,
        details={"from": prev_status, "to": to_status, "summary": summary},
    )
    db.commit()
    db.refresh(inc)
    return inc


def add_incident_comment(
    db: Session,
    organization_id: int,
    incident_key: str,
    *,
    author: str,
    body: str,
) -> IncidentComment:
    inc = db.scalar(
        select(Incident).where(
            Incident.organization_id == organization_id,
            Incident.incident_key == incident_key,
        )
    )
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_key} not found.")

    comment = IncidentComment(incident_id=inc.id, author=author, body=body)
    db.add(comment)
    db.add(
        IncidentTimelineEvent(
            incident_id=inc.id,
            event_type="COMMENT",
            actor=author,
            summary=f"Comment added by {author}: {body[:120]}",
            details_json={},
        )
    )
    db.commit()
    db.refresh(comment)
    return comment


def correlate_anomalies_to_incidents(
    db: Session,
    organization_id: int,
    anomalies: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Process leaf/downstream anomalies before gateway callers to avoid cascade duplicates."""
    ordered = sorted(
        anomalies,
        key=lambda a: (
            a["source_service"] in {"api-gateway", "customer-portal"},
            a["source_service"],
        ),
    )
    alerts_out: list[dict[str, Any]] = []
    incidents_out: list[str] = []
    for anom in ordered:
        alert, alert_created = upsert_alert_from_anomaly(db, organization_id, anom)
        inc, inc_created = ensure_incident_for_alert(db, organization_id, alert)
        alerts_out.append(
            {
                "alert_key": alert.alert_key,
                "source_service": alert.source_service,
                "created": alert_created,
                "incident_key": inc.incident_key,
                "incident_created": inc_created,
            }
        )
        if inc.incident_key not in incidents_out:
            incidents_out.append(inc.incident_key)
    return alerts_out, incidents_out
