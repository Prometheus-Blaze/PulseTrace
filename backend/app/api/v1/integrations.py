from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user
from backend.app.db.base import utc_now
from backend.app.db.models import IntegrationMessageRecord, Organization, User
from backend.app.db.session import get_db
from backend.app.schemas.operations import IntegrationMessageIn, IntegrationMessageOut

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.post(
    "/messages",
    response_model=IntegrationMessageOut,
    status_code=status.HTTP_201_CREATED,
)
def upsert_integration_message(
    payload: IntegrationMessageIn,
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> IntegrationMessageOut:
    existing = db.scalar(
        select(IntegrationMessageRecord).where(
            IntegrationMessageRecord.organization_id == org.id,
            IntegrationMessageRecord.message_id == payload.message_id,
        )
    )
    now = utc_now()
    if existing is None:
        record = IntegrationMessageRecord(
            organization_id=org.id,
            message_id=payload.message_id,
            correlation_id=payload.correlation_id,
            trace_id=payload.trace_id,
            source_service=payload.source_service,
            target_service=payload.target_service,
            event_type=payload.event_type,
            business_key=payload.business_key,
            status=payload.status,
            attempt_count=payload.attempt_count,
            last_error=payload.last_error,
            payload_json=payload.payload_json,
            created_at=now,
            updated_at=now,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return IntegrationMessageOut.model_validate(record)

    existing.status = payload.status
    existing.attempt_count = payload.attempt_count
    existing.last_error = payload.last_error
    existing.updated_at = now
    db.commit()
    db.refresh(existing)
    return IntegrationMessageOut.model_validate(existing)


@router.get("/messages", response_model=list[IntegrationMessageOut])
def list_integration_messages(
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    business_key: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[IntegrationMessageOut]:
    stmt = select(IntegrationMessageRecord).where(
        IntegrationMessageRecord.organization_id == org.id
    )
    if status_filter:
        stmt = stmt.where(IntegrationMessageRecord.status == status_filter)
    if business_key:
        stmt = stmt.where(IntegrationMessageRecord.business_key == business_key)
    stmt = stmt.order_by(
        desc(IntegrationMessageRecord.updated_at), desc(IntegrationMessageRecord.id)
    ).limit(limit)
    return [IntegrationMessageOut.model_validate(r) for r in db.scalars(stmt).all()]
