"""Incident scenario catalogue browser and executable fault orchestration endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import Organization, SimulationRun, User
from backend.app.services.simulation_service import inject_fault
from evaluation.catalogue import SCENARIO_CATEGORIES, get_scenario_by_id, load_scenario_catalogue
from evaluation.runner import mark_fault_injected, record_experiment_start

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


class ScenarioExecuteRequest(BaseModel):
    intensity_override: float | None = Field(default=None, ge=0.0, le=10000.0)
    ttl_seconds: int = Field(default=150, ge=15, le=900)


@router.get("")
def list_scenarios(
    category: str | None = Query(default=None),
    execution_status: str | None = Query(default=None),
    compound_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    cat = load_scenario_catalogue()
    items = cat.scenarios
    if category:
        items = [s for s in items if s.category == category]
    if execution_status:
        items = [s for s in items if s.execution_status == execution_status]
    if compound_only:
        items = [s for s in items if s.compound]
    if search:
        q = search.strip().lower()
        items = [
            s
            for s in items
            if q in s.scenario_id.lower()
            or q in s.name.lower()
            or q in s.description.lower()
            or any(q in svc.lower() for svc in s.affected_services)
        ]

    return {
        "version": cat.version,
        "categories": SCENARIO_CATEGORIES,
        "total_in_catalogue": len(cat.scenarios),
        "executable_count": sum(1 for s in cat.scenarios if s.execution_status == "EXECUTABLE"),
        "documented_only_count": sum(
            1 for s in cat.scenarios if s.execution_status == "DOCUMENTED_ONLY"
        ),
        "compound_count": sum(1 for s in cat.scenarios if s.compound),
        "filtered_count": len(items),
        "scenarios": [s.model_dump() for s in items],
    }


@router.get("/{scenario_id}")
def get_scenario_detail(
    scenario_id: str,
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    sc = get_scenario_by_id(scenario_id)
    if sc is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    return sc.model_dump()


@router.post("/{scenario_id}/execute")
def execute_catalogue_scenario(
    scenario_id: str,
    payload: ScenarioExecuteRequest,
    user: User = Depends(require_permission("faults:inject")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute an EXECUTABLE single or compound scenario in isolated local-sandbox."""
    sc = get_scenario_by_id(scenario_id)
    if sc is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    if sc.execution_status != "EXECUTABLE":
        raise HTTPException(
            status_code=400,
            detail=f"Scenario '{scenario_id}' is DOCUMENTED_ONLY and not locally executable.",
        )

    lead_fault = sc.supported_fault_mechanisms[0]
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
        service_name=lead_fault.target_service,
        since_override=active_run.started_at if active_run else None,
    )

    intensity_used = (
        payload.intensity_override
        if payload.intensity_override is not None
        else lead_fault.default_intensity
    )
    record_experiment_start(
        db,
        org.id,
        experiment_id=exp_id,
        scenario_code=sc.scenario_id,
        injected_service=lead_fault.target_service,
        injected_fault_type=lead_fault.fault_type,
        injected_params={
            "intensity": intensity_used,
            "ttl_seconds": payload.ttl_seconds,
            "fault_count": len(sc.supported_fault_mechanisms),
        },
        baseline_metrics={
            "p50_ms": baseline["p50_ms"],
            "p95_ms": baseline["p95_ms"],
            "error_rate": baseline["error_rate"],
            "span_count": baseline["total_spans"],
        },
    )

    injected_faults: list[dict[str, Any]] = []
    for idx, fspec in enumerate(sc.supported_fault_mechanisms):
        val = intensity_used if idx == 0 else fspec.default_intensity
        res = inject_fault(
            db,
            org.id,
            target_service=fspec.target_service,
            fault_type=fspec.fault_type,
            intensity=val,
            ttl_seconds=payload.ttl_seconds,
            experiment_id=exp_id,
            actor=user.email_synthetic,
        )
        injected_faults.append(
            {
                "fault_id": res["fault"].fault_id,
                "target_service": fspec.target_service,
                "fault_type": fspec.fault_type,
                "delivered_to_service": res["delivered_to_service"],
            }
        )

    mark_fault_injected(db, org.id, exp_id)
    return {
        "experiment_id": exp_id,
        "scenario_id": sc.scenario_id,
        "compound": sc.compound,
        "injected_faults": injected_faults,
        "baseline_metrics": baseline,
    }
