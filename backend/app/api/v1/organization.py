from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user, require_permission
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


class OrganizationCreateRequest(BaseModel):
    slug: str = Field(..., min_length=3, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]+$")
    name: str = Field(..., min_length=3, max_length=160)
    industry: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="")


@router.get("")
def list_visible_organizations(
    _user: User = Depends(require_permission("organization:manage")),
    org: Organization = Depends(get_default_org),
) -> list[dict[str, Any]]:
    """Return the caller's scoped tenant organization (cross-tenant isolation enforced)."""
    return [
        {
            "id": org.id,
            "slug": org.slug,
            "name": org.name,
            "industry": org.industry,
            "description": org.description,
            "created_at": org.created_at.isoformat(),
        }
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreateRequest,
    actor: User = Depends(require_permission("organization:manage")),
    caller_org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Configure a new synthetic enterprise organization (admin permission required)."""
    existing = db.scalar(select(Organization).where(Organization.slug == payload.slug))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Organization slug '{payload.slug}' already exists.",
        )
    new_org = Organization(
        slug=payload.slug,
        name=payload.name,
        industry=payload.industry,
        description=payload.description,
    )
    db.add(new_org)
    db.flush()
    db.add(
        AuditEvent(
            organization_id=caller_org.id,
            actor_type="user",
            actor_id=actor.email_synthetic,
            action="ORGANIZATION_CREATED",
            resource_type="organization",
            resource_id=new_org.slug,
            details_json={"name": new_org.name, "industry": new_org.industry},
        )
    )
    db.commit()
    db.refresh(new_org)
    return {
        "id": new_org.id,
        "slug": new_org.slug,
        "name": new_org.name,
        "industry": new_org.industry,
        "description": new_org.description,
        "created_at": new_org.created_at.isoformat(),
    }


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
            "current_milestone": "Phase 3 (Production Readiness, OTLP & Security Assurance)",
            "implemented_modules": [
                "command_centre",
                "simulation_lab",
                "observability",
                "cmdb_topology",
                "business_processes",
                "incidents_and_alerts",
                "problem_management",
                "change_management",
                "runbooks_and_sops",
                "pulseql_ai",
                "analytics_and_slos",
                "benchmarks",
                "jobs_and_integrations",
                "audit_log_hash_chain",
                "rbac_11_roles",
            ],
            "external_dependencies_status": {
                "postgresql_ci": "Prepared in GitHub Actions workflow & Alembic 0001-0005",
                "docker_compose": "Prepared with core/simulator/observability/full profiles",
                "llm_provider": "Configurable server-side OpenAI adapter (disabled without key)",
            },
        },
    )
