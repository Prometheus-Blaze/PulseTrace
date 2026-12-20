"""Reproducible benchmark runner and report export endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import AuditEvent, Organization, User
from evaluation.benchmark import list_benchmark_runs, run_benchmark_suite

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


class BenchmarkRunRequest(BaseModel):
    seed: int = Field(default=42, ge=1, le=999999)
    include_compound: bool = Field(default=True)


@router.get("")
def get_benchmarks(
    limit: int = Query(default=20, ge=1, le=50),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_benchmark_runs(db, org.id, limit=limit)


@router.post("/run")
def execute_benchmark(
    payload: BenchmarkRunRequest,
    user: User = Depends(require_permission("benchmarks:run")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = run_benchmark_suite(
        db,
        org.id,
        seed=payload.seed,
        include_compound=payload.include_compound,
    )
    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action="BENCHMARK_EXECUTED",
            resource_type="benchmark",
            resource_id=res["benchmark_key"],
            details_json={"seed": payload.seed, "include_compound": payload.include_compound},
        )
    )
    db.commit()
    return res
