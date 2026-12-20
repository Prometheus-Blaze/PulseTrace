"""SLO and Contractual SLA Management API endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import AuditEvent, Organization, SLODefinition, User
from backend.app.services.slo_service import evaluate_slos

router = APIRouter(prefix="/slos", tags=["slos"])

SUPPORTED_SLO_METRICS = {
    "availability_pct",
    "p95_latency_ms",
    "mtta_seconds",
    "mttr_seconds",
    "process_completion_pct",
    "integration_success_pct",
    "job_success_pct",
}


class SLOCreateRequest(BaseModel):
    name: str = Field(..., min_length=4, max_length=200)
    objective_type: Literal["SLO", "SLA"] = "SLO"
    target_service: str | None = Field(default=None, max_length=100)
    process_code: str | None = Field(default=None, max_length=60)
    metric_name: str
    target_value: float = Field(..., gt=0.0)
    window_days: int = Field(default=30, ge=1, le=90)


@router.get("")
def list_evaluated_slos(
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return evaluate_slos(db, org.id)


@router.post("")
def create_slo_definition(
    payload: SLOCreateRequest,
    user: User = Depends(require_permission("slos:write")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.metric_name not in SUPPORTED_SLO_METRICS:
        allowed = sorted(SUPPORTED_SLO_METRICS)
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported metric_name '{payload.metric_name}'. Allowed: {allowed}",
        )
    cnt = len(
        db.scalars(select(SLODefinition.id).where(SLODefinition.organization_id == org.id)).all()
    )
    key = f"{payload.objective_type}-CUSTOM-{cnt + 1:03d}"
    row = SLODefinition(
        organization_id=org.id,
        slo_key=key,
        name=payload.name,
        objective_type=payload.objective_type,
        target_service=payload.target_service,
        process_code=payload.process_code,
        metric_name=payload.metric_name,
        target_value=payload.target_value,
        window_days=payload.window_days,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="SLO_CREATED",
            resource_type="slo",
            resource_id=key,
            details_json={"metric_name": payload.metric_name, "target": payload.target_value},
        )
    )
    db.commit()
    return next(s for s in evaluate_slos(db, org.id) if s["slo_key"] == key)
