"""Simulation control endpoints."""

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
from backend.app.db.models import Organization, SimulationRun, User
from backend.app.services.simulation_service import simulation_controller

router = APIRouter(prefix="/simulation", tags=["simulation"])


class SimulationStartRequest(BaseModel):
    name: str = Field(default="Northstar Live Simulation", min_length=2, max_length=160)
    process_code: str = Field(default="ORDER_TO_CASH", max_length=60)
    orders_per_minute: float = Field(default=18.0, ge=1.0, le=120.0)
    concurrency: int = Field(default=2, ge=1, le=4)
    duration_seconds: int = Field(default=120, ge=10, le=1800)
    random_seed: int = Field(default=42)
    min_amount: float = Field(default=150.0, ge=1.0)
    max_amount: float = Field(default=1500.0, ge=1.0)
    failure_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    participating_services: list[str] | None = None


def _serialize_run(run: SimulationRun) -> dict[str, Any]:
    return {
        "run_key": run.run_key,
        "name": run.name,
        "process_code": run.process_code,
        "status": run.status,
        "orders_per_minute": run.orders_per_minute,
        "concurrency": run.concurrency,
        "duration_seconds": run.duration_seconds,
        "random_seed": run.random_seed,
        "min_amount": run.min_amount,
        "max_amount": run.max_amount,
        "failure_probability": run.failure_probability,
        "participating_services": run.participating_services_json,
        "stats": run.stats_json,
        "started_at": run.started_at.isoformat(),
        "paused_at": run.paused_at.isoformat() if run.paused_at else None,
        "ended_at": run.ended_at.isoformat() if run.ended_at else None,
    }


@router.get("/status")
def get_simulation_status(
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    latest = db.scalar(
        select(SimulationRun)
        .where(SimulationRun.organization_id == org.id)
        .order_by(desc(SimulationRun.created_at))
    )
    history = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.organization_id == org.id)
        .order_by(desc(SimulationRun.created_at))
        .limit(15)
    ).all()
    return {
        "active_run": _serialize_run(latest) if latest else None,
        "history": [_serialize_run(r) for r in history],
    }


@router.post("/start")
def start_simulation(
    payload: SimulationStartRequest,
    user: User = Depends(require_permission("simulation:control")),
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
            detail="Simulation control rate limit exceeded; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    run = simulation_controller.start(
        db,
        org.id,
        name=payload.name,
        process_code=payload.process_code,
        orders_per_minute=payload.orders_per_minute,
        concurrency=payload.concurrency,
        duration_seconds=payload.duration_seconds,
        random_seed=payload.random_seed,
        min_amount=payload.min_amount,
        max_amount=payload.max_amount,
        failure_probability=payload.failure_probability,
        participating_services=payload.participating_services,
        actor=user.email_synthetic,
    )
    return _serialize_run(run)


@router.post("/pause")
def pause_simulation(
    _user: User = Depends(require_permission("simulation:control")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _serialize_run(simulation_controller.pause(db, org.id))


@router.post("/resume")
def resume_simulation(
    _user: User = Depends(require_permission("simulation:control")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _serialize_run(simulation_controller.resume(db, org.id))


@router.post("/stop")
def stop_simulation(
    _user: User = Depends(require_permission("simulation:control")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _serialize_run(simulation_controller.stop(db, org.id))


@router.post("/reset")
def reset_simulation(
    _user: User = Depends(require_permission("simulation:control")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return simulation_controller.reset(db, org.id)


@router.get("/history")
def list_simulation_history(
    limit: int = Query(default=25, ge=1, le=100),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    runs = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.organization_id == org.id)
        .order_by(desc(SimulationRun.created_at))
        .limit(limit)
    ).all()
    return [_serialize_run(r) for r in runs]
