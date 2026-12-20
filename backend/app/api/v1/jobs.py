from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user
from backend.app.db.base import utc_now
from backend.app.db.models import Organization, ScheduledJobRun, User
from backend.app.db.session import get_db
from backend.app.schemas.operations import JobRunIn, JobRunOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/runs", response_model=JobRunOut, status_code=status.HTTP_201_CREATED)
def upsert_job_run(
    payload: JobRunIn,
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> JobRunOut:
    existing = db.scalar(
        select(ScheduledJobRun).where(
            ScheduledJobRun.organization_id == org.id,
            ScheduledJobRun.job_run_id == payload.job_run_id,
        )
    )
    now = utc_now()
    if existing is None:
        run = ScheduledJobRun(
            organization_id=org.id,
            job_run_id=payload.job_run_id,
            job_code=payload.job_code,
            job_name=payload.job_name,
            status=payload.status,
            scheduled_for=payload.scheduled_for or now,
            started_at=payload.started_at or now,
            completed_at=payload.completed_at,
            duration_ms=payload.duration_ms,
            retry_count=payload.retry_count,
            summary_json=payload.summary_json,
            error_message=payload.error_message,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return JobRunOut.model_validate(run)

    existing.status = payload.status
    existing.completed_at = payload.completed_at or now
    existing.duration_ms = payload.duration_ms
    existing.retry_count = payload.retry_count
    existing.summary_json = payload.summary_json
    existing.error_message = payload.error_message
    db.commit()
    db.refresh(existing)
    return JobRunOut.model_validate(existing)


@router.get("/runs", response_model=list[JobRunOut])
def list_job_runs(
    job_code: str | None = Query(default=None, max_length=80),
    status_filter: str | None = Query(default=None, alias="status", max_length=30),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[JobRunOut]:
    stmt = select(ScheduledJobRun).where(ScheduledJobRun.organization_id == org.id)
    if job_code:
        stmt = stmt.where(ScheduledJobRun.job_code == job_code)
    if status_filter:
        stmt = stmt.where(ScheduledJobRun.status == status_filter)
    stmt = stmt.order_by(desc(ScheduledJobRun.started_at), desc(ScheduledJobRun.id)).limit(limit)
    return [JobRunOut.model_validate(r) for r in db.scalars(stmt).all()]
