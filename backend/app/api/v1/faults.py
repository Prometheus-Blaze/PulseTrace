"""Sandbox fault-injection management endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.config import get_settings
from backend.app.core.rate_limiter import get_rate_limiter
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import FaultInjection, Organization, User
from backend.app.services.simulation_service import (
    deactivate_fault,
    get_service_url_map,
    inject_fault,
    reconcile_expired_faults,
    reset_all_faults,
)
from simulator.common.fault_hooks import SUPPORTED_FAULT_TYPES, check_fault_injection_allowed

router = APIRouter(prefix="/faults", tags=["faults"])


class FaultInjectRequest(BaseModel):
    target_service: str = Field(..., min_length=2, max_length=100)
    fault_type: str = Field(..., min_length=2, max_length=60)
    intensity: float = Field(default=500.0, ge=0.0, le=10000.0)
    ttl_seconds: int = Field(default=120, ge=5, le=900)
    experiment_id: str | None = Field(default=None, max_length=80)
    params: dict[str, Any] = Field(default_factory=dict)


def _serialize_fault(row: FaultInjection) -> dict[str, Any]:
    return {
        "fault_id": row.fault_id,
        "experiment_id": row.experiment_id,
        "target_service": row.target_service,
        "fault_type": row.fault_type,
        "intensity": row.intensity,
        "params": row.params_json,
        "active": row.active,
        "auto_rolled_back": row.auto_rolled_back,
        "started_at": row.started_at.isoformat(),
        "expires_at": row.expires_at.isoformat(),
        "deactivated_at": row.deactivated_at.isoformat() if row.deactivated_at else None,
        "created_by": row.created_by,
    }


@router.get("/catalog")
def get_fault_catalog(
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    from backend.app.core.config import get_settings

    settings = get_settings()
    if settings.serverless_demo_mode:
        return {
            "sandbox_enabled": True,
            "environment_tag": "vercel-serverless-demo",
            "supported_services": sorted(get_service_url_map().keys()),
            "fault_types": [{"fault_type": k, **v} for k, v in SUPPORTED_FAULT_TYPES.items()],
        }
    guard = check_fault_injection_allowed()
    return {
        "sandbox_enabled": guard.enabled,
        "environment_tag": guard.environment_tag,
        "supported_services": sorted(get_service_url_map().keys()),
        "fault_types": [{"fault_type": k, **v} for k, v in SUPPORTED_FAULT_TYPES.items()],
    }


@router.get("")
def list_faults(
    active_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    reconcile_expired_faults(db, org.id)
    stmt = select(FaultInjection).where(FaultInjection.organization_id == org.id)
    if active_only:
        stmt = stmt.where(FaultInjection.active.is_(True))
    rows = db.scalars(stmt.order_by(desc(FaultInjection.started_at)).limit(limit)).all()
    return [_serialize_fault(r) for r in rows]


@router.post("/inject")
def create_fault_injection(
    payload: FaultInjectRequest,
    user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limited, retry_s = get_rate_limiter().hit(
        f"sim:{org.id}:{user.id}",
        limit=get_settings().rate_limit_sim_per_min,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=429,
            detail="Fault injection rate limit exceeded; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    res = inject_fault(
        db,
        org.id,
        target_service=payload.target_service,
        fault_type=payload.fault_type,
        intensity=payload.intensity,
        ttl_seconds=payload.ttl_seconds,
        experiment_id=payload.experiment_id,
        params=payload.params,
        actor=user.email_synthetic,
    )
    return {
        "fault": _serialize_fault(res["fault"]),
        "delivered_to_service": res["delivered_to_service"],
        "delivery_error": res["delivery_error"],
    }


@router.post("/{fault_id}/deactivate")
def stop_fault_injection(
    fault_id: str,
    _user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = deactivate_fault(db, org.id, fault_id)
    return _serialize_fault(row)


@router.post("/reset-all")
def emergency_reset_faults(
    _user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    count = reset_all_faults(db, org.id)
    return {"deactivated_count": count}
