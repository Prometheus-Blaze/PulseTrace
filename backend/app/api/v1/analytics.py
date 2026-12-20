"""Operational & Executive Analytics API and CSV report export endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db, get_default_org
from backend.app.core.rbac import require_permission
from backend.app.db.models import Organization, User
from backend.app.services.analytics_service import (
    compute_operational_analytics,
    export_analytics_csv,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary")
def get_analytics_summary(
    window_days: int = Query(default=30, ge=1, le=90),
    business_unit: str | None = Query(default=None),
    process_code: str | None = Query(default=None),
    service_name: str | None = Query(default=None),
    team_code: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    owner: str | None = Query(default=None),
    _user: User = Depends(require_permission("analytics:read")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_operational_analytics(
        db,
        org.id,
        window_days=window_days,
        business_unit=business_unit,
        process_code=process_code,
        service_name=service_name,
        team_code=team_code,
        severity=severity,
        owner=owner,
    )


@router.get("/export.csv")
def download_analytics_csv(
    window_days: int = Query(default=30, ge=1, le=90),
    business_unit: str | None = Query(default=None),
    process_code: str | None = Query(default=None),
    service_name: str | None = Query(default=None),
    team_code: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    owner: str | None = Query(default=None),
    _user: User = Depends(require_permission("analytics:read")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    summary = compute_operational_analytics(
        db,
        org.id,
        window_days=window_days,
        business_unit=business_unit,
        process_code=process_code,
        service_name=service_name,
        team_code=team_code,
        severity=severity,
        owner=owner,
    )
    csv_text = export_analytics_csv(summary)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="pulsetrace-analytics.csv"'},
    )
