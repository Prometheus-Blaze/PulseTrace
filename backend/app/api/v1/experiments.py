"""Experiment orchestration and post-hoc ground-truth evaluation endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import EvaluationGroundTruth, Organization, SimulationRun, User
from backend.app.services.simulation_service import inject_fault, reset_all_faults
from evaluation.runner import (
    evaluate_experiment,
    mark_fault_injected,
    mark_fault_removed,
    record_experiment_start,
)

router = APIRouter(prefix="/experiments", tags=["experiments"])


class StartExperimentRequest(BaseModel):
    scenario_code: str = Field(default="PAYMENT_DATABASE_DEGRADATION")
    target_service: str = Field(default="payment-service")
    fault_type: str = Field(default="db_operation_delay")
    intensity: float = Field(default=550.0, ge=50.0, le=5000.0)
    ttl_seconds: int = Field(default=180, ge=15, le=900)


class EvaluateExperimentRequest(BaseModel):
    incident_key: str | None = None


@router.get("")
def list_experiments(
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(EvaluationGroundTruth)
        .where(EvaluationGroundTruth.organization_id == org.id)
        .order_by(desc(EvaluationGroundTruth.started_at))
        .limit(20)
    ).all()
    return [
        {
            "experiment_id": r.experiment_id,
            "scenario_code": r.scenario_code,
            "injected_service": r.injected_service,
            "injected_fault_type": r.injected_fault_type,
            "injected_params": r.injected_params_json,
            "baseline_metrics": r.baseline_metrics_json,
            "incident_key": r.incident_key,
            "status": r.status,
            "started_at": r.started_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "evaluation_report": r.evaluation_report_json,
        }
        for r in rows
    ]


@router.post("/start-with-fault")
def start_experiment_and_inject_fault(
    payload: StartExperimentRequest,
    user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Capture baseline metrics into isolated ground truth and inject the target fault."""
    exp_id = f"EXP-{datetime.now(UTC).strftime('%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    active_run = db.scalar(
        select(SimulationRun)
        .where(
            SimulationRun.organization_id == org.id,
            SimulationRun.status == "RUNNING",
        )
        .order_by(desc(SimulationRun.started_at))
    )
    baseline = compute_telemetry_metrics(
        db,
        org.id,
        window_minutes=2,
        service_name=payload.target_service,
        since_override=active_run.started_at if active_run else None,
    )
    record_experiment_start(
        db,
        org.id,
        experiment_id=exp_id,
        scenario_code=payload.scenario_code,
        injected_service=payload.target_service,
        injected_fault_type=payload.fault_type,
        injected_params={"intensity": payload.intensity, "ttl_seconds": payload.ttl_seconds},
        baseline_metrics={
            "p50_ms": baseline["p50_ms"],
            "p95_ms": baseline["p95_ms"],
            "error_rate": baseline["error_rate"],
            "span_count": baseline["total_spans"],
        },
    )
    inj_res = inject_fault(
        db,
        org.id,
        target_service=payload.target_service,
        fault_type=payload.fault_type,
        intensity=payload.intensity,
        ttl_seconds=payload.ttl_seconds,
        experiment_id=exp_id,
        actor=user.email_synthetic,
    )
    mark_fault_injected(db, org.id, exp_id)
    return {
        "experiment_id": exp_id,
        "scenario_code": payload.scenario_code,
        "fault_id": inj_res["fault"].fault_id,
        "delivered_to_service": inj_res["delivered_to_service"],
        "baseline_metrics": baseline,
    }


@router.post("/{experiment_id}/recover")
def recover_experiment_fault(
    experiment_id: str,
    incident_key: str | None = None,
    _user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cleared = reset_all_faults(db, org.id)
    mark_fault_removed(db, org.id, experiment_id, incident_key=incident_key)
    return {"experiment_id": experiment_id, "cleared_faults": cleared}


@router.post("/{experiment_id}/evaluate")
def run_experiment_evaluation(
    experiment_id: str,
    payload: EvaluateExperimentRequest,
    _user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return evaluate_experiment(
            db, org.id, experiment_id=experiment_id, incident_key=payload.incident_key
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
