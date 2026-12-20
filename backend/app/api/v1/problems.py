"""Problem Management API endpoints (PRB records, known errors, recurring incident links)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import AuditEvent, Incident, Organization, ProblemRecord, User

router = APIRouter(prefix="/problems", tags=["problems"])

PROBLEM_STATUSES = ["Open", "Investigating", "KnownError", "Resolved", "Closed"]


class ProblemCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=240)
    description: str = Field(default="")
    root_cause_summary: str = Field(default="")
    known_error_ref: str | None = Field(default=None, max_length=80)
    workaround: str = Field(default="")
    corrective_action: str = Field(default="")
    owner_team: str | None = Field(default=None, max_length=80)
    assignee: str | None = Field(default=None, max_length=160)
    affected_services: list[str] = Field(default_factory=list)
    affected_processes: list[str] = Field(default_factory=list)
    linked_incident_keys: list[str] = Field(default_factory=list)


class ProblemUpdateRequest(BaseModel):
    status: str | None = None
    root_cause_summary: str | None = None
    known_error_ref: str | None = None
    workaround: str | None = None
    corrective_action: str | None = None
    link_incident_keys: list[str] | None = None


def _serialize_problem(p: ProblemRecord) -> dict[str, Any]:
    return {
        "problem_key": p.problem_key,
        "title": p.title,
        "description": p.description,
        "status": p.status,
        "root_cause_summary": p.root_cause_summary,
        "known_error_ref": p.known_error_ref,
        "workaround": p.workaround,
        "corrective_action": p.corrective_action,
        "owner_team": p.owner_team,
        "assignee": p.assignee,
        "affected_services": p.affected_services_json,
        "affected_processes": p.affected_processes_json,
        "linked_incident_keys": p.linked_incident_keys_json,
        "recurrence_count": len(p.linked_incident_keys_json),
        "resolved_at": p.resolved_at.isoformat() if p.resolved_at else None,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


def _sync_incident_problem_links(
    db: Session, org_id: int, problem_key: str, incident_keys: list[str]
) -> None:
    if not incident_keys:
        return
    incs = db.scalars(
        select(Incident).where(
            Incident.organization_id == org_id,
            Incident.incident_key.in_(incident_keys),
        )
    ).all()
    for inc in incs:
        inc.problem_key = problem_key


@router.get("")
def list_problems(
    status: str | None = Query(default=None),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(ProblemRecord).where(ProblemRecord.organization_id == org.id)
    if status:
        stmt = stmt.where(ProblemRecord.status == status)
    rows = db.scalars(stmt.order_by(desc(ProblemRecord.created_at))).all()
    return [_serialize_problem(r) for r in rows]


@router.post("")
def create_problem(
    payload: ProblemCreateRequest,
    user: User = Depends(require_permission("problems:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cnt = len(
        db.scalars(select(ProblemRecord.id).where(ProblemRecord.organization_id == org.id)).all()
    )
    key = f"PRB-{cnt + 1:04d}"
    row = ProblemRecord(
        organization_id=org.id,
        problem_key=key,
        title=payload.title,
        description=payload.description,
        status="KnownError" if payload.known_error_ref else "Open",
        root_cause_summary=payload.root_cause_summary,
        known_error_ref=payload.known_error_ref,
        workaround=payload.workaround,
        corrective_action=payload.corrective_action,
        owner_team=payload.owner_team,
        assignee=payload.assignee or user.email_synthetic,
        affected_services_json=payload.affected_services,
        affected_processes_json=payload.affected_processes,
        linked_incident_keys_json=sorted(set(payload.linked_incident_keys)),
    )
    db.add(row)
    db.flush()
    _sync_incident_problem_links(db, org.id, key, row.linked_incident_keys_json)
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="PROBLEM_CREATED",
            resource_type="problem",
            resource_id=key,
            details_json={"linked_incidents": row.linked_incident_keys_json},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_problem(row)


@router.patch("/{problem_key}")
def update_problem(
    problem_key: str,
    payload: ProblemUpdateRequest,
    user: User = Depends(require_permission("problems:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = db.scalar(
        select(ProblemRecord).where(
            ProblemRecord.organization_id == org.id,
            ProblemRecord.problem_key == problem_key,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Problem {problem_key} not found.")

    if payload.status is not None:
        if payload.status not in PROBLEM_STATUSES:
            raise HTTPException(status_code=422, detail=f"Invalid problem status: {payload.status}")
        row.status = payload.status
        if payload.status in {"Resolved", "Closed"} and row.resolved_at is None:
            row.resolved_at = datetime.now(UTC)
    if payload.root_cause_summary is not None:
        row.root_cause_summary = payload.root_cause_summary
    if payload.known_error_ref is not None:
        row.known_error_ref = payload.known_error_ref
    if payload.workaround is not None:
        row.workaround = payload.workaround
    if payload.corrective_action is not None:
        row.corrective_action = payload.corrective_action
    if payload.link_incident_keys:
        merged = sorted(set(row.linked_incident_keys_json) | set(payload.link_incident_keys))
        row.linked_incident_keys_json = merged
        _sync_incident_problem_links(db, org.id, row.problem_key, merged)

    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="PROBLEM_UPDATED",
            resource_type="problem",
            resource_id=row.problem_key,
            details_json={"status": row.status, "linked": row.linked_incident_keys_json},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_problem(row)
