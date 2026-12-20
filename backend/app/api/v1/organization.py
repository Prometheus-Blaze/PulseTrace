from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user
from backend.app.db.models import (
    AuditEvent,
    BusinessProcess,
    CIRelationship,
    ConfigItem,
    IntegrationMessageRecord,
    Organization,
    ProcessTransaction,
    ScheduledJobRun,
    Team,
    TelemetrySpan,
    User,
)
from backend.app.db.session import get_db
from backend.app.schemas.common import (
    BusinessUnitOut,
    OrganizationSummaryOut,
    TeamOut,
    UserSummaryOut,
)

router = APIRouter(prefix="/organizations", tags=["organization"])


@router.get("/current", response_model=OrganizationSummaryOut)
def get_current_organization(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> OrganizationSummaryOut:
    loaded_org = db.scalar(
        select(Organization)
        .options(selectinload(Organization.business_units))
        .where(Organization.id == org.id)
    )
    assert loaded_org is not None
    teams = db.scalars(select(Team).where(Team.organization_id == org.id).order_by(Team.name)).all()
    users = db.scalars(
        select(User).where(User.organization_id == org.id).order_by(User.display_name)
    ).all()

    counts = {
        "business_units": len(loaded_org.business_units),
        "teams": len(teams),
        "users": len(users),
        "config_items": int(
            db.scalar(select(func.count(ConfigItem.id)).where(ConfigItem.organization_id == org.id))
            or 0
        ),
        "relationships": int(
            db.scalar(
                select(func.count(CIRelationship.id)).where(
                    CIRelationship.organization_id == org.id
                )
            )
            or 0
        ),
        "business_processes": int(
            db.scalar(
                select(func.count(BusinessProcess.id)).where(
                    BusinessProcess.organization_id == org.id
                )
            )
            or 0
        ),
        "transactions_total": int(
            db.scalar(
                select(func.count(ProcessTransaction.id)).where(
                    ProcessTransaction.organization_id == org.id
                )
            )
            or 0
        ),
        "transactions_completed": int(
            db.scalar(
                select(func.count(ProcessTransaction.id)).where(
                    ProcessTransaction.organization_id == org.id,
                    ProcessTransaction.status == "COMPLETED",
                )
            )
            or 0
        ),
        "transactions_failed": int(
            db.scalar(
                select(func.count(ProcessTransaction.id)).where(
                    ProcessTransaction.organization_id == org.id,
                    ProcessTransaction.status.in_(["FAILED", "COMPENSATED"]),
                )
            )
            or 0
        ),
        "telemetry_spans": int(
            db.scalar(
                select(func.count(TelemetrySpan.id)).where(TelemetrySpan.organization_id == org.id)
            )
            or 0
        ),
        "integration_messages": int(
            db.scalar(
                select(func.count(IntegrationMessageRecord.id)).where(
                    IntegrationMessageRecord.organization_id == org.id
                )
            )
            or 0
        ),
        "scheduled_job_runs": int(
            db.scalar(
                select(func.count(ScheduledJobRun.id)).where(
                    ScheduledJobRun.organization_id == org.id
                )
            )
            or 0
        ),
        "audit_events": int(
            db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.organization_id == org.id))
            or 0
        ),
    }

    return OrganizationSummaryOut(
        id=loaded_org.id,
        slug=loaded_org.slug,
        name=loaded_org.name,
        industry=loaded_org.industry,
        description=loaded_org.description,
        business_units=[BusinessUnitOut.model_validate(bu) for bu in loaded_org.business_units],
        teams=[TeamOut.model_validate(t) for t in teams],
        users=[UserSummaryOut.model_validate(u) for u in users],
        counts=counts,
        phase_status={
            "current_milestone": "Phase 1b (All 4 Processes & 13-Service Simulation)",
            "implemented_modules": [
                "command_centre",
                "business_processes",
                "cmdb",
                "integrations_feed",
                "jobs_feed",
                "audit_log",
            ],
            "planned_modules": {
                "observability": "Phase 2",
                "scenario_lab": "Phase 3",
                "alerts": "Phase 4",
                "incidents": "Phase 5",
                "problems": "Phase 5",
                "changes": "Phase 5",
                "jobs": "Phase 5",
                "integrations": "Phase 5",
                "runbooks": "Phase 5",
                "analytics": "Phase 5/8",
                "pulseql_ai": "Phase 7",
            },
        },
    )
