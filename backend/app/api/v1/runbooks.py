"""Knowledge Base and Allowlisted Runbook Execution API endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import (
    AuditEvent,
    Incident,
    Organization,
    RunbookDocument,
    RunbookExecution,
    User,
)
from backend.app.services.runbook_service import (
    ALLOWLISTED_RUNBOOK_ACTIONS,
    initiate_runbook_execution,
    run_allowlisted_steps,
    validate_runbook_steps,
)

router = APIRouter(prefix="/runbooks", tags=["runbooks"])


class RunbookCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=240)
    category: str = Field(default="IncidentResponse", max_length=40)
    version: str = Field(default="1.0.0", max_length=20)
    risk_level: str = Field(default="Low", max_length=20)
    requires_approval: bool = True
    owner_team: str | None = Field(default=None, max_length=80)
    target_service: str | None = Field(default=None, max_length=100)
    prerequisites: list[str] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(..., min_length=1)
    expected_outcome: str = Field(default="")


class RunbookExecuteRequest(BaseModel):
    incident_key: str | None = None


def _serialize_doc(d: RunbookDocument) -> dict[str, Any]:
    return {
        "runbook_key": d.runbook_key,
        "title": d.title,
        "category": d.category,
        "version": d.version,
        "risk_level": d.risk_level,
        "requires_approval": d.requires_approval,
        "owner_team": d.owner_team,
        "target_service": d.target_service,
        "prerequisites": d.prerequisites_json,
        "steps": d.steps_json,
        "expected_outcome": d.expected_outcome,
        "updated_at": d.updated_at.isoformat(),
    }


def _serialize_exec(e: RunbookExecution) -> dict[str, Any]:
    return {
        "execution_key": e.execution_key,
        "runbook_key": e.runbook_key,
        "incident_key": e.incident_key,
        "status": e.status,
        "requested_by": e.requested_by,
        "approved_by": e.approved_by,
        "step_results": e.step_results_json,
        "executed_at": e.executed_at.isoformat(),
        "completed_at": e.completed_at.isoformat() if e.completed_at else None,
    }


@router.get("/actions")
def list_allowlisted_actions(
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return {"allowlisted_actions": ALLOWLISTED_RUNBOOK_ACTIONS}


@router.get("")
def list_runbooks(
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    docs = db.scalars(
        select(RunbookDocument)
        .where(RunbookDocument.organization_id == org.id)
        .order_by(RunbookDocument.runbook_key)
    ).all()
    execs = db.scalars(
        select(RunbookExecution)
        .where(RunbookExecution.organization_id == org.id)
        .order_by(desc(RunbookExecution.executed_at))
        .limit(30)
    ).all()
    return {
        "runbooks": [_serialize_doc(d) for d in docs],
        "executions": [_serialize_exec(e) for e in execs],
    }


@router.post("")
def create_runbook(
    payload: RunbookCreateRequest,
    user: User = Depends(require_permission("runbooks:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    validate_runbook_steps(payload.steps)
    cnt = len(
        db.scalars(
            select(RunbookDocument.id).where(RunbookDocument.organization_id == org.id)
        ).all()
    )
    key = f"RBK-{cnt + 1:04d}"
    doc = RunbookDocument(
        organization_id=org.id,
        runbook_key=key,
        title=payload.title,
        category=payload.category,
        version=payload.version,
        risk_level=payload.risk_level,
        requires_approval=payload.requires_approval,
        owner_team=payload.owner_team,
        target_service=payload.target_service,
        prerequisites_json=payload.prerequisites,
        steps_json=payload.steps,
        expected_outcome=payload.expected_outcome,
    )
    db.add(doc)
    db.flush()
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="RUNBOOK_CREATED",
            resource_type="runbook",
            resource_id=key,
            details_json={"version": payload.version, "risk_level": payload.risk_level},
        )
    )
    db.commit()
    db.refresh(doc)
    return _serialize_doc(doc)


@router.post("/{runbook_key}/execute")
def execute_runbook(
    runbook_key: str,
    payload: RunbookExecuteRequest,
    user: User = Depends(require_permission("runbooks:execute")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    doc = db.scalar(
        select(RunbookDocument).where(
            RunbookDocument.organization_id == org.id,
            RunbookDocument.runbook_key == runbook_key,
        )
    )
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Runbook {runbook_key} not found.")

    if payload.incident_key:
        inc = db.scalar(
            select(Incident).where(
                Incident.organization_id == org.id,
                Incident.incident_key == payload.incident_key,
            )
        )
        if inc is not None:
            inc.recommended_runbook_key = doc.runbook_key

    ex = initiate_runbook_execution(
        db,
        org.id,
        doc=doc,
        requested_by=user.email_synthetic,
        incident_key=payload.incident_key,
    )
    return _serialize_exec(ex)


@router.post("/executions/{execution_key}/approve")
def approve_runbook_execution(
    execution_key: str,
    user: User = Depends(require_permission("ai:approve_action")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ex = db.scalar(
        select(RunbookExecution).where(
            RunbookExecution.organization_id == org.id,
            RunbookExecution.execution_key == execution_key,
        )
    )
    if ex is None:
        raise HTTPException(status_code=404, detail=f"Execution {execution_key} not found.")
    if ex.status != "PendingApproval":
        raise HTTPException(
            status_code=422,
            detail=f"Execution {execution_key} is '{ex.status}', not PendingApproval.",
        )

    doc = db.scalar(
        select(RunbookDocument).where(
            RunbookDocument.organization_id == org.id,
            RunbookDocument.runbook_key == ex.runbook_key,
        )
    )
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Runbook {ex.runbook_key} not found.")

    ex.approved_by = user.email_synthetic
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="RUNBOOK_APPROVED",
            resource_type="runbook",
            resource_id=ex.execution_key,
            details_json={"runbook_key": doc.runbook_key},
        )
    )
    db.flush()
    updated = run_allowlisted_steps(
        db, org.id, doc=doc, execution=ex, actor_email=user.email_synthetic
    )
    return _serialize_exec(updated)
