"""Change and Release Management API endpoints with approval workflow and incident correlation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import AuditEvent, ChangeRequest, Incident, Organization, User

router = APIRouter(prefix="/changes", tags=["changes"])


class ChangeCreateRequest(BaseModel):
    title: str = Field(..., min_length=4, max_length=240)
    description: str = Field(default="")
    category: str = Field(default="Normal", max_length=30)
    risk_level: str = Field(default="Medium", max_length=20)
    target_service: str = Field(..., min_length=2, max_length=100)
    implementation_plan: str = Field(default="")
    validation_plan: str = Field(default="")
    rollback_plan: str = Field(default="")
    linked_incident_keys: list[str] = Field(default_factory=list)


class ChangeDeployRequest(BaseModel):
    linked_incident_keys: list[str] = Field(default_factory=list)


def _serialize_change(c: ChangeRequest) -> dict[str, Any]:
    return {
        "change_key": c.change_key,
        "title": c.title,
        "description": c.description,
        "category": c.category,
        "risk_level": c.risk_level,
        "status": c.status,
        "target_service": c.target_service,
        "owner_email": c.owner_email,
        "approver_email": c.approver_email,
        "implementation_plan": c.implementation_plan,
        "validation_plan": c.validation_plan,
        "rollback_plan": c.rollback_plan,
        "deployed_at": c.deployed_at.isoformat() if c.deployed_at else None,
        "linked_incident_keys": c.linked_incident_keys_json,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


def _get_change_or_404(db: Session, org_id: int, change_key: str) -> ChangeRequest:
    row = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.organization_id == org_id,
            ChangeRequest.change_key == change_key,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"ChangeRequest {change_key} not found.")
    return row


@router.get("")
def list_changes(
    status: str | None = Query(default=None),
    target_service: str | None = Query(default=None),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(ChangeRequest).where(ChangeRequest.organization_id == org.id)
    if status:
        stmt = stmt.where(ChangeRequest.status == status)
    if target_service:
        stmt = stmt.where(ChangeRequest.target_service == target_service)
    rows = db.scalars(stmt.order_by(desc(ChangeRequest.created_at))).all()
    return [_serialize_change(r) for r in rows]


@router.post("")
def create_change(
    payload: ChangeCreateRequest,
    user: User = Depends(require_permission("changes:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cnt = len(
        db.scalars(select(ChangeRequest.id).where(ChangeRequest.organization_id == org.id)).all()
    )
    key = f"CHG-{cnt + 1:04d}"
    row = ChangeRequest(
        organization_id=org.id,
        change_key=key,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        risk_level=payload.risk_level,
        status="Requested",
        target_service=payload.target_service,
        owner_email=user.email_synthetic,
        implementation_plan=payload.implementation_plan,
        validation_plan=payload.validation_plan,
        rollback_plan=payload.rollback_plan,
        linked_incident_keys_json=sorted(set(payload.linked_incident_keys)),
    )
    db.add(row)
    db.flush()
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="CHANGE_CREATED",
            resource_type="change",
            resource_id=key,
            details_json={"target_service": payload.target_service, "risk": payload.risk_level},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_change(row)


@router.post("/{change_key}/approve")
def approve_change(
    change_key: str,
    user: User = Depends(require_permission("changes:approve")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_change_or_404(db, org.id, change_key)
    if row.status != "Requested":
        raise HTTPException(
            status_code=422, detail=f"Change {change_key} cannot be approved from '{row.status}'."
        )
    row.status = "Approved"
    row.approver_email = user.email_synthetic
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="CHANGE_APPROVED",
            resource_type="change",
            resource_id=change_key,
            details_json={"target_service": row.target_service},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_change(row)


@router.post("/{change_key}/deploy")
def deploy_change(
    change_key: str,
    payload: ChangeDeployRequest,
    user: User = Depends(require_permission("changes:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_change_or_404(db, org.id, change_key)
    if row.status not in {"Approved", "Implementing"}:
        raise HTTPException(
            status_code=422,
            detail=f"Change {change_key} must be Approved (currently '{row.status}').",
        )
    row.status = "Deployed"
    row.deployed_at = datetime.now(UTC)
    merged_incs = sorted(set(row.linked_incident_keys_json) | set(payload.linked_incident_keys))
    row.linked_incident_keys_json = merged_incs
    if merged_incs:
        for inc in db.scalars(
            select(Incident).where(
                Incident.organization_id == org.id,
                Incident.incident_key.in_(merged_incs),
            )
        ).all():
            inc.related_change_key = row.change_key

    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="CHANGE_DEPLOYED",
            resource_type="change",
            resource_id=change_key,
            details_json={"target_service": row.target_service},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_change(row)


@router.post("/{change_key}/rollback")
def rollback_change(
    change_key: str,
    user: User = Depends(require_permission("changes:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_change_or_404(db, org.id, change_key)
    if row.status != "Deployed":
        raise HTTPException(
            status_code=422,
            detail=f"Only Deployed changes can be rolled back (currently '{row.status}').",
        )
    row.status = "RolledBack"
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="CHANGE_ROLLED_BACK",
            resource_type="change",
            resource_id=change_key,
            details_json={"target_service": row.target_service},
        )
    )
    db.commit()
    db.refresh(row)
    return _serialize_change(row)
