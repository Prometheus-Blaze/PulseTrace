"""Notification Service (port 8110): idempotent async event consumer."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, String, Text, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.outbox import make_inbox_model
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import current_trace_ids


def _utc_now() -> datetime:
    return datetime.now(UTC)


class NotificationBase(DeclarativeBase):
    """Tables owned exclusively by notification-service."""


SimInboxConsumed = make_inbox_model(NotificationBase)


class SimNotification(NotificationBase):
    __tablename__ = "sim_notifications"

    notification_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    correlation_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    business_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    recipient: Mapped[str] = mapped_column(String(140), nullable=False)
    channel: Mapped[str] = mapped_column(String(30), nullable=False, default="EMAIL_SYNTHETIC")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


def init_notification_db() -> None:
    init_service_tables("notification-service", NotificationBase)


get_db = make_service_db_dependency("notification-service")

app, tracer = create_simulator_app(
    service_name="notification-service",
    title="Northstar Notification Service",
    description="Idempotent asynchronous notification consumer preserving W3C trace continuity.",
    init_hook=init_notification_db,
)


class EventConsumeIn(BaseModel):
    message_id: str = Field(min_length=2, max_length=80)
    correlation_id: str = Field(min_length=2, max_length=80)
    trace_id: str | None = Field(default=None, max_length=64)
    source_service: str = Field(min_length=2, max_length=80)
    event_type: str = Field(min_length=2, max_length=80)
    business_key: str = Field(min_length=2, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)


class NotificationOut(BaseModel):
    notification_id: str
    message_id: str
    correlation_id: str
    trace_id: str | None
    event_type: str
    business_key: str
    recipient: str
    summary: str
    duplicate_ignored: bool = False


@app.post("/events/consume", response_model=NotificationOut)
def consume_event(payload: EventConsumeIn, db: Session = Depends(get_db)) -> NotificationOut:
    with tracer.start_as_current_span("notification.consume_event") as span:
        span.set_attribute("integration.message_id", payload.message_id)
        span.set_attribute("integration.event_type", payload.event_type)

        already = db.scalar(
            select(SimInboxConsumed).where(
                SimInboxConsumed.message_id == payload.message_id,
                SimInboxConsumed.consumer_service == "notification-service",
            )
        )
        if already is not None:
            existing = db.scalar(
                select(SimNotification).where(SimNotification.message_id == payload.message_id)
            )
            assert existing is not None
            return NotificationOut(
                notification_id=existing.notification_id,
                message_id=existing.message_id,
                correlation_id=existing.correlation_id,
                trace_id=existing.trace_id,
                event_type=existing.event_type,
                business_key=existing.business_key,
                recipient=existing.recipient,
                summary=existing.summary,
                duplicate_ignored=True,
            )

        active_trace_id, _ = current_trace_ids()
        effective_trace = active_trace_id or payload.trace_id
        recipient = str(
            payload.payload.get("recipient")
            or payload.payload.get("customer_ref")
            or "ops-notifications@northstar.example"
        )
        summary = str(
            payload.payload.get("summary")
            or f"Event {payload.event_type} recorded for {payload.business_key}."
        )
        notif_id = f"NTF-{uuid.uuid4().hex[:10].upper()}"

        db.add(
            SimInboxConsumed(
                message_id=payload.message_id,
                consumer_service="notification-service",
                event_type=payload.event_type,
                trace_id=effective_trace,
            )
        )
        notif = SimNotification(
            notification_id=notif_id,
            message_id=payload.message_id,
            correlation_id=payload.correlation_id,
            trace_id=effective_trace,
            event_type=payload.event_type,
            business_key=payload.business_key,
            recipient=recipient,
            summary=summary,
            payload_json=payload.payload,
        )
        db.add(notif)
        db.commit()

        return NotificationOut(
            notification_id=notif.notification_id,
            message_id=notif.message_id,
            correlation_id=notif.correlation_id,
            trace_id=notif.trace_id,
            event_type=notif.event_type,
            business_key=notif.business_key,
            recipient=notif.recipient,
            summary=notif.summary,
            duplicate_ignored=False,
        )


@app.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    business_key: str | None = Query(default=None),
    recipient: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[NotificationOut]:
    stmt = select(SimNotification)
    if business_key:
        stmt = stmt.where(SimNotification.business_key == business_key)
    if recipient:
        stmt = stmt.where(SimNotification.recipient == recipient)
    rows = db.scalars(stmt.order_by(desc(SimNotification.created_at)).limit(limit)).all()
    return [
        NotificationOut(
            notification_id=r.notification_id,
            message_id=r.message_id,
            correlation_id=r.correlation_id,
            trace_id=r.trace_id,
            event_type=r.event_type,
            business_key=r.business_key,
            recipient=r.recipient,
            summary=r.summary,
        )
        for r in rows
    ]
