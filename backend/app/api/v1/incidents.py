"""Incident management, alert correlation, and anomaly detection endpoints."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import detect_service_anomalies
from analytics.rca import analyze_incident_rca
from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.db.models import (
    Alert,
    Incident,
    IncidentComment,
    IncidentEvidence,
    IncidentTimelineEvent,
    Organization,
    User,
)
from backend.app.services.incident_service import (
    INCIDENT_LIFECYCLE_STATES,
    add_incident_comment,
    correlate_anomalies_to_incidents,
    create_incident,
    transition_incident,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])


class IncidentCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=240)
    description: str = Field(default="")
    severity: str = Field(default="high")
    priority: str = Field(default="P2")
    affected_service: str = Field(..., min_length=2, max_length=100)


class IncidentTransitionRequest(BaseModel):
    to_status: str = Field(..., min_length=2, max_length=30)
    actor: str = Field(default="sre@northstar.sim", max_length=120)
    assigned_team: str | None = Field(default=None, max_length=80)
    assigned_to: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=300)
    resolution_summary: str | None = Field(default=None)


class IncidentCommentRequest(BaseModel):
    author: str = Field(default="sre@northstar.sim", max_length=120)
    body: str = Field(..., min_length=1, max_length=2000)


def _serialize_incident(inc: Incident) -> dict[str, Any]:
    return {
        "incident_key": inc.incident_key,
        "title": inc.title,
        "description": inc.description,
        "severity": inc.severity,
        "priority": inc.priority,
        "status": inc.status,
        "affected_service": inc.affected_service,
        "affected_services": inc.affected_services_json,
        "affected_processes": inc.affected_processes_json,
        "assigned_team": inc.assigned_team,
        "assigned_to": inc.assigned_to,
        "problem_key": inc.problem_key,
        "related_change_key": inc.related_change_key,
        "recommended_runbook_key": inc.recommended_runbook_key,
        "rca_summary": inc.rca_summary_json,
        "resolution_summary": inc.resolution_summary,
        "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "closed_at": inc.closed_at.isoformat() if inc.closed_at else None,
        "created_at": inc.created_at.isoformat(),
        "updated_at": inc.updated_at.isoformat(),
    }


@router.get("/lifecycle")
def get_lifecycle_states(
    _user: User = Depends(get_current_user),
) -> dict[str, list[str]]:
    return {"states": INCIDENT_LIFECYCLE_STATES}


@router.get("/alerts")
def list_alerts(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Alert).where(Alert.organization_id == org.id)
    if status:
        stmt = stmt.where(Alert.status == status)
    alerts = db.scalars(stmt.order_by(desc(Alert.last_seen_at)).limit(limit)).all()
    inc_ids = {a.incident_id for a in alerts if a.incident_id is not None}
    inc_map: dict[int, str] = {}
    if inc_ids:
        for inc in db.scalars(select(Incident).where(Incident.id.in_(inc_ids))).all():
            inc_map[inc.id] = inc.incident_key
    return [
        {
            "alert_key": a.alert_key,
            "fingerprint": a.fingerprint,
            "source_service": a.source_service,
            "title": a.title,
            "severity": a.severity,
            "status": a.status,
            "metric_name": a.metric_name,
            "observed_value": a.observed_value,
            "threshold_value": a.threshold_value,
            "occurrence_count": a.occurrence_count,
            "incident_key": inc_map.get(a.incident_id) if a.incident_id else None,
            "first_seen_at": a.first_seen_at.isoformat(),
            "last_seen_at": a.last_seen_at.isoformat(),
        }
        for a in alerts
    ]


@router.post("/detect")
def run_anomaly_detection(
    recent_minutes: int = Query(default=5, ge=1, le=60),
    _user: User = Depends(require_permission("incidents:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run deterministic anomaly detection and auto-create/correlate alerts & incidents."""
    t0 = time.perf_counter()
    anomalies = detect_service_anomalies(db, org.id, recent_minutes=recent_minutes)
    alerts_out, incidents_out = correlate_anomalies_to_incidents(db, org.id, anomalies)
    get_self_telemetry().record_detection((time.perf_counter() - t0) * 1000.0)
    return {
        "anomalies_detected": len(anomalies),
        "alerts": alerts_out,
        "incident_keys": incidents_out,
    }


@router.get("")
def list_incidents(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Incident).where(Incident.organization_id == org.id)
    if status:
        stmt = stmt.where(Incident.status == status)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    rows = db.scalars(stmt.order_by(desc(Incident.created_at)).limit(limit)).all()
    return [_serialize_incident(r) for r in rows]


@router.post("")
def create_manual_incident(
    payload: IncidentCreateRequest,
    user: User = Depends(require_permission("incidents:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inc = create_incident(
        db,
        org.id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        priority=payload.priority,
        affected_service=payload.affected_service,
        actor=user.email_synthetic,
        run_rca=True,
    )
    return _serialize_incident(inc)


@router.get("/{incident_key}")
def get_incident_detail(
    incident_key: str,
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inc = db.scalar(
        select(Incident).where(
            Incident.organization_id == org.id,
            Incident.incident_key == incident_key,
        )
    )
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_key} not found.")

    timeline = db.scalars(
        select(IncidentTimelineEvent)
        .where(IncidentTimelineEvent.incident_id == inc.id)
        .order_by(IncidentTimelineEvent.occurred_at)
    ).all()
    comments = db.scalars(
        select(IncidentComment)
        .where(IncidentComment.incident_id == inc.id)
        .order_by(IncidentComment.created_at)
    ).all()
    evidence = db.scalars(
        select(IncidentEvidence)
        .where(IncidentEvidence.incident_id == inc.id)
        .order_by(IncidentEvidence.created_at)
    ).all()
    alerts = db.scalars(select(Alert).where(Alert.incident_id == inc.id)).all()

    return {
        "incident": _serialize_incident(inc),
        "timeline": [
            {
                "id": t.id,
                "event_type": t.event_type,
                "actor": t.actor,
                "from_status": t.from_status,
                "to_status": t.to_status,
                "summary": t.summary,
                "details": t.details_json,
                "occurred_at": t.occurred_at.isoformat(),
            }
            for t in timeline
        ],
        "comments": [
            {
                "id": c.id,
                "author": c.author,
                "body": c.body,
                "created_at": c.created_at.isoformat(),
            }
            for c in comments
        ],
        "evidence": [
            {
                "id": e.id,
                "evidence_type": e.evidence_type,
                "source_service": e.source_service,
                "reference_id": e.reference_id,
                "summary": e.summary,
                "data": e.data_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in evidence
        ],
        "alerts": [
            {
                "alert_key": a.alert_key,
                "title": a.title,
                "severity": a.severity,
                "status": a.status,
                "metric_name": a.metric_name,
                "observed_value": a.observed_value,
                "threshold_value": a.threshold_value,
                "occurrence_count": a.occurrence_count,
            }
            for a in alerts
        ],
    }


@router.post("/{incident_key}/transition")
def transition_incident_state(
    incident_key: str,
    payload: IncidentTransitionRequest,
    user: User = Depends(require_permission("incidents:transition")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inc = transition_incident(
        db,
        org.id,
        incident_key,
        to_status=payload.to_status,
        actor=user.email_synthetic,
        assigned_team=payload.assigned_team,
        assigned_to=payload.assigned_to,
        note=payload.note,
        resolution_summary=payload.resolution_summary,
    )
    return _serialize_incident(inc)


@router.post("/{incident_key}/comments")
def post_incident_comment(
    incident_key: str,
    payload: IncidentCommentRequest,
    user: User = Depends(require_permission("incidents:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    comment = add_incident_comment(
        db,
        org.id,
        incident_key,
        author=user.email_synthetic,
        body=payload.body,
    )
    return {
        "id": comment.id,
        "author": comment.author,
        "body": comment.body,
        "created_at": comment.created_at.isoformat(),
    }


@router.post("/{incident_key}/reanalyze")
def reanalyze_incident_rca(
    incident_key: str,
    _user: User = Depends(require_permission("incidents:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inc = db.scalar(
        select(Incident).where(
            Incident.organization_id == org.id,
            Incident.incident_key == incident_key,
        )
    )
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_key} not found.")
    t0 = time.perf_counter()
    rca = analyze_incident_rca(db, org.id, affected_service=inc.affected_service)
    get_self_telemetry().record_rca((time.perf_counter() - t0) * 1000.0)
    inc.rca_summary_json = rca
    inc.affected_services_json = rca.get("affected_services", [inc.affected_service])
    inc.affected_processes_json = rca.get("affected_processes", [])
    db.commit()
    db.refresh(inc)
    return _serialize_incident(inc)
