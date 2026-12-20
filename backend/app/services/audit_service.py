from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.db.models import AuditEvent


def record_audit_event(
    db: Session,
    *,
    organization_id: int | None,
    action: str,
    resource_type: str,
    resource_id: str,
    actor_type: str = "system",
    actor_id: str = "system",
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an audit event within the caller's transaction boundary."""
    event = AuditEvent(
        organization_id=organization_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        details_json=details or {},
    )
    db.add(event)
    return event


def list_audit_events(
    db: Session,
    *,
    organization_id: int,
    action: str | None = None,
    resource_type: str | None = None,
    limit: int = 100,
) -> list[AuditEvent]:
    stmt = select(AuditEvent).where(AuditEvent.organization_id == organization_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    stmt = stmt.order_by(desc(AuditEvent.occurred_at), desc(AuditEvent.id)).limit(limit)
    return list(db.scalars(stmt).all())
