"""Integration Gateway Service (port 8109): durable outbox bus, retries, DLQ & replay."""

import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import current_trace_ids, inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


class IntegrationBase(DeclarativeBase):
    """Tables owned exclusively by integration-gateway."""


class SimIntegrationMessage(IntegrationBase):
    __tablename__ = "sim_integration_messages"

    message_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    traceparent: Mapped[str | None] = mapped_column(String(140), nullable=True)
    source_service: Mapped[str] = mapped_column(String(80), nullable=False)
    target_service: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    business_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )


class SimDeliveryAttempt(IntegrationBase):
    __tablename__ = "sim_delivery_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("sim_integration_messages.message_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    target_url: Mapped[str] = mapped_column(String(255), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class SimDeadLetterMessage(IntegrationBase):
    __tablename__ = "sim_dead_letter_messages"

    message_id: Mapped[str] = mapped_column(
        ForeignKey("sim_integration_messages.message_id", ondelete="CASCADE"), primary_key=True
    )
    target_service: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    replayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dead_lettered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


def init_integration_db() -> None:
    init_service_tables("integration-gateway", IntegrationBase)


get_db = make_service_db_dependency("integration-gateway")

app, tracer = create_simulator_app(
    service_name="integration-gateway",
    title="Northstar Integration Gateway",
    description=(
        "Durable asynchronous event router with duplicate suppression, bounded retries, "
        "dead-letter queue, replay recovery, and W3C traceparent preservation."
    ),
    init_hook=init_integration_db,
)


class PublishMessageIn(BaseModel):
    message_id: str | None = Field(default=None, max_length=80)
    correlation_id: str = Field(min_length=2, max_length=80)
    trace_id: str | None = Field(default=None, max_length=64)
    traceparent: str | None = Field(default=None, max_length=140)
    source_service: str = Field(min_length=2, max_length=80)
    target_service: str = Field(default="notification-service", max_length=80)
    event_type: str = Field(min_length=2, max_length=80)
    business_key: str = Field(min_length=2, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=5)


class MessageOut(BaseModel):
    message_id: str
    correlation_id: str
    trace_id: str | None
    source_service: str
    target_service: str
    event_type: str
    business_key: str
    status: str
    attempt_count: int
    last_error: str | None
    duplicate_suppressed: bool = False


class DeliveryAttemptOut(BaseModel):
    attempt_number: int
    target_url: str
    http_status: int | None
    error_message: str | None


class MessageDetailOut(MessageOut):
    payload_json: dict[str, Any]
    attempts: list[DeliveryAttemptOut]


def _resolve_target_consume_url(target_service: str) -> str | None:
    settings = get_sim_settings()
    mapping = {
        "notification-service": f"{settings.notification_service_url.rstrip('/')}/events/consume",
        "analytics-service": f"{settings.analytics_service_url.rstrip('/')}/events/consume",
    }
    return mapping.get(target_service)


def _mirror_to_pulsetrace(msg: SimIntegrationMessage) -> None:
    settings = get_sim_settings()
    if not settings.report_telemetry_to_backend or not settings.pulsetrace_api_url:
        return
    try:
        with httpx.Client(timeout=2.0) as client:
            client.post(
                f"{settings.pulsetrace_api_url.rstrip('/')}/api/v1/integrations/messages",
                json={
                    "message_id": msg.message_id,
                    "correlation_id": msg.correlation_id,
                    "trace_id": msg.trace_id,
                    "source_service": msg.source_service,
                    "target_service": msg.target_service,
                    "event_type": msg.event_type,
                    "business_key": msg.business_key,
                    "status": msg.status,
                    "attempt_count": msg.attempt_count,
                    "last_error": msg.last_error,
                    "payload_json": msg.payload_json,
                },
                headers=inject_trace_headers(),
            )
    except httpx.HTTPError:
        return


def _attempt_delivery(db: Session, msg: SimIntegrationMessage, *, is_replay: bool = False) -> None:
    target_url = _resolve_target_consume_url(msg.target_service)
    if target_url is None:
        msg.status = "DEAD_LETTERED"
        msg.last_error = f"Unknown target subscriber '{msg.target_service}'."
        if db.get(SimDeadLetterMessage, msg.message_id) is None:
            db.add(
                SimDeadLetterMessage(
                    message_id=msg.message_id,
                    target_service=msg.target_service,
                    event_type=msg.event_type,
                    reason=msg.last_error,
                )
            )
        db.commit()
        _mirror_to_pulsetrace(msg)
        return

    headers = {"traceparent": msg.traceparent} if msg.traceparent else inject_trace_headers()
    envelope = {
        "message_id": msg.message_id,
        "correlation_id": msg.correlation_id,
        "trace_id": msg.trace_id,
        "source_service": msg.source_service,
        "event_type": msg.event_type,
        "business_key": msg.business_key,
        "payload": msg.payload_json,
    }

    attempts_budget = 1 if is_replay else msg.max_attempts
    last_err: str | None = None
    with httpx.Client(timeout=2.5) as client:
        for i in range(attempts_budget):
            msg.attempt_count += 1
            http_status: int | None = None
            err_msg: str | None = None
            try:
                resp = client.post(target_url, json=envelope, headers=headers)
                http_status = resp.status_code
                if resp.status_code < 400:
                    db.add(
                        SimDeliveryAttempt(
                            message_id=msg.message_id,
                            attempt_number=msg.attempt_count,
                            target_url=target_url,
                            http_status=http_status,
                        )
                    )
                    msg.status = "RECOVERED_DELIVERED" if is_replay else "DELIVERED"
                    msg.last_error = None
                    if is_replay:
                        dlq = db.get(SimDeadLetterMessage, msg.message_id)
                        if dlq is not None:
                            dlq.replayed_at = _utc_now()
                    db.commit()
                    _mirror_to_pulsetrace(msg)
                    return
                err_msg = f"HTTP_{resp.status_code}: {resp.text[:160]}"
            except httpx.HTTPError as exc:
                err_msg = f"{type(exc).__name__}: {exc}"

            last_err = err_msg
            db.add(
                SimDeliveryAttempt(
                    message_id=msg.message_id,
                    attempt_number=msg.attempt_count,
                    target_url=target_url,
                    http_status=http_status,
                    error_message=err_msg,
                )
            )
            db.commit()
            # Schema mismatch (422) is non-retryable — move immediately to DLQ
            if http_status == 422:
                break
            if i < attempts_budget - 1:
                time.sleep(0.05 * (2**i))

    msg.status = "DEAD_LETTERED"
    msg.last_error = last_err or "Delivery failed after bounded retries."
    if db.get(SimDeadLetterMessage, msg.message_id) is None:
        db.add(
            SimDeadLetterMessage(
                message_id=msg.message_id,
                target_service=msg.target_service,
                event_type=msg.event_type,
                reason=msg.last_error,
            )
        )
    db.commit()
    _mirror_to_pulsetrace(msg)


@app.post("/messages/publish", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def publish_message(payload: PublishMessageIn, db: Session = Depends(get_db)) -> MessageOut:
    with tracer.start_as_current_span("integration.publish_and_route") as span:
        msg_id = payload.message_id or f"MSG-{uuid.uuid4().hex[:12].upper()}"
        existing = db.get(SimIntegrationMessage, msg_id)
        if existing is not None:
            span.set_attribute("integration.duplicate_suppressed", True)
            return MessageOut(
                message_id=existing.message_id,
                correlation_id=existing.correlation_id,
                trace_id=existing.trace_id,
                source_service=existing.source_service,
                target_service=existing.target_service,
                event_type=existing.event_type,
                business_key=existing.business_key,
                status=existing.status,
                attempt_count=existing.attempt_count,
                last_error=existing.last_error,
                duplicate_suppressed=True,
            )

        trace_id, _ = current_trace_ids()
        headers = inject_trace_headers()
        msg = SimIntegrationMessage(
            message_id=msg_id,
            correlation_id=payload.correlation_id,
            trace_id=payload.trace_id or trace_id,
            traceparent=payload.traceparent or headers.get("traceparent"),
            source_service=payload.source_service,
            target_service=payload.target_service,
            event_type=payload.event_type,
            business_key=payload.business_key,
            payload_json=payload.payload,
            status="PENDING",
            max_attempts=payload.max_attempts,
        )
        db.add(msg)
        db.commit()

        _attempt_delivery(db, msg, is_replay=False)
        db.refresh(msg)
        return MessageOut(
            message_id=msg.message_id,
            correlation_id=msg.correlation_id,
            trace_id=msg.trace_id,
            source_service=msg.source_service,
            target_service=msg.target_service,
            event_type=msg.event_type,
            business_key=msg.business_key,
            status=msg.status,
            attempt_count=msg.attempt_count,
            last_error=msg.last_error,
            duplicate_suppressed=False,
        )


@app.get("/messages", response_model=list[MessageOut])
def list_messages(
    status_filter: str | None = Query(default=None, alias="status"),
    business_key: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    stmt = select(SimIntegrationMessage)
    if status_filter:
        stmt = stmt.where(SimIntegrationMessage.status == status_filter)
    if business_key:
        stmt = stmt.where(SimIntegrationMessage.business_key == business_key)
    rows = db.scalars(stmt.order_by(desc(SimIntegrationMessage.created_at)).limit(limit)).all()
    return [
        MessageOut(
            message_id=r.message_id,
            correlation_id=r.correlation_id,
            trace_id=r.trace_id,
            source_service=r.source_service,
            target_service=r.target_service,
            event_type=r.event_type,
            business_key=r.business_key,
            status=r.status,
            attempt_count=r.attempt_count,
            last_error=r.last_error,
        )
        for r in rows
    ]


@app.get("/messages/{message_id}", response_model=MessageDetailOut)
def get_message(message_id: str, db: Session = Depends(get_db)) -> MessageDetailOut:
    msg = db.get(SimIntegrationMessage, message_id)
    if msg is None:
        raise ServiceError(
            status_code=404, code="MESSAGE_NOT_FOUND", message=f"Message '{message_id}' not found."
        )
    attempts = db.scalars(
        select(SimDeliveryAttempt)
        .where(SimDeliveryAttempt.message_id == message_id)
        .order_by(SimDeliveryAttempt.attempt_number)
    ).all()
    return MessageDetailOut(
        message_id=msg.message_id,
        correlation_id=msg.correlation_id,
        trace_id=msg.trace_id,
        source_service=msg.source_service,
        target_service=msg.target_service,
        event_type=msg.event_type,
        business_key=msg.business_key,
        status=msg.status,
        attempt_count=msg.attempt_count,
        last_error=msg.last_error,
        payload_json=msg.payload_json,
        attempts=[
            DeliveryAttemptOut(
                attempt_number=a.attempt_number,
                target_url=a.target_url,
                http_status=a.http_status,
                error_message=a.error_message,
            )
            for a in attempts
        ],
    )


@app.get("/dlq", response_model=list[MessageOut])
def list_dlq(db: Session = Depends(get_db)) -> list[MessageOut]:
    rows = db.scalars(
        select(SimIntegrationMessage)
        .where(SimIntegrationMessage.status == "DEAD_LETTERED")
        .order_by(desc(SimIntegrationMessage.updated_at))
    ).all()
    return [
        MessageOut(
            message_id=r.message_id,
            correlation_id=r.correlation_id,
            trace_id=r.trace_id,
            source_service=r.source_service,
            target_service=r.target_service,
            event_type=r.event_type,
            business_key=r.business_key,
            status=r.status,
            attempt_count=r.attempt_count,
            last_error=r.last_error,
        )
        for r in rows
    ]


@app.post("/dlq/{message_id}/replay", response_model=MessageOut)
def replay_dlq_message(message_id: str, db: Session = Depends(get_db)) -> MessageOut:
    with tracer.start_as_current_span("integration.dlq_replay"):
        msg = db.get(SimIntegrationMessage, message_id)
        if msg is None:
            raise ServiceError(
                status_code=404,
                code="MESSAGE_NOT_FOUND",
                message=f"Message '{message_id}' not found.",
            )
        if msg.status != "DEAD_LETTERED":
            raise ServiceError(
                status_code=409,
                code="MESSAGE_NOT_IN_DLQ",
                message=f"Message '{message_id}' is in status '{msg.status}', not DEAD_LETTERED.",
            )
        _attempt_delivery(db, msg, is_replay=True)
        db.refresh(msg)
        return MessageOut(
            message_id=msg.message_id,
            correlation_id=msg.correlation_id,
            trace_id=msg.trace_id,
            source_service=msg.source_service,
            target_service=msg.target_service,
            event_type=msg.event_type,
            business_key=msg.business_key,
            status=msg.status,
            attempt_count=msg.attempt_count,
            last_error=msg.last_error,
        )
