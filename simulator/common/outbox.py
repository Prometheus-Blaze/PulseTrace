"""Reusable Transactional Outbox & Idempotent Consumer Inbox helpers (Objective 4)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import JSON, DateTime, Integer, String, Text, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.telemetry import current_trace_ids, inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


def make_outbox_model(base: type[DeclarativeBase]) -> type[Any]:
    """Attach a local `sim_outbox_events` table to a publishing service's DeclarativeBase."""

    class SimOutboxEvent(base):  # type: ignore[valid-type, misc]
        __tablename__ = "sim_outbox_events"

        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        message_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
        correlation_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
        trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
        traceparent: Mapped[str | None] = mapped_column(String(140), nullable=True)
        event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
        target_service: Mapped[str] = mapped_column(
            String(80), nullable=False, default="notification-service"
        )
        business_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
        payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
        status: Mapped[str] = mapped_column(
            String(30), nullable=False, default="PENDING", index=True
        )
        attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
        last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
        created_at: Mapped[datetime] = mapped_column(
            DateTime(timezone=True), default=_utc_now, nullable=False
        )
        published_at: Mapped[datetime | None] = mapped_column(
            DateTime(timezone=True), nullable=True
        )

    return SimOutboxEvent


def make_inbox_model(base: type[DeclarativeBase]) -> type[Any]:
    """Attach `sim_inbox_consumed` table to a consumer service's DeclarativeBase."""

    class SimInboxConsumed(base):  # type: ignore[valid-type, misc]
        __tablename__ = "sim_inbox_consumed"

        message_id: Mapped[str] = mapped_column(String(80), primary_key=True)
        consumer_service: Mapped[str] = mapped_column(String(80), primary_key=True)
        event_type: Mapped[str] = mapped_column(String(80), nullable=False)
        trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
        consumed_at: Mapped[datetime] = mapped_column(
            DateTime(timezone=True), default=_utc_now, nullable=False
        )

    return SimInboxConsumed


def enqueue_outbox_event(
    db: Session,
    outbox_cls: type[Any],
    *,
    event_type: str,
    business_key: str,
    correlation_id: str,
    payload: dict[str, Any],
    target_service: str = "notification-service",
    message_id: str | None = None,
) -> Any:
    """Stage an outbox record inside the caller's uncommitted DB transaction."""
    trace_id, _ = current_trace_ids()
    headers = inject_trace_headers()
    row = outbox_cls(
        message_id=message_id or f"MSG-{uuid.uuid4().hex[:12].upper()}",
        correlation_id=correlation_id,
        trace_id=trace_id,
        traceparent=headers.get("traceparent"),
        event_type=event_type,
        target_service=target_service,
        business_key=business_key,
        payload_json=payload,
        status="PENDING",
    )
    db.add(row)
    return row


def flush_outbox_events(
    db: Session,
    outbox_cls: type[Any],
    *,
    integration_gateway_url: str,
    source_service: str,
    limit: int = 50,
) -> dict[str, int]:
    """Best-effort dispatch of PENDING outbox events to integration-gateway."""
    if not integration_gateway_url:
        return {"published": 0, "failed": 0}
    pending = db.scalars(
        select(outbox_cls)
        .where(outbox_cls.status == "PENDING")
        .order_by(outbox_cls.id)
        .limit(limit)
    ).all()
    if not pending:
        return {"published": 0, "failed": 0}

    published = 0
    failed = 0
    endpoint = f"{integration_gateway_url.rstrip('/')}/messages/publish"
    with httpx.Client(timeout=3.0) as client:
        for row in pending:
            row.attempts += 1
            headers = (
                {"traceparent": row.traceparent} if row.traceparent else inject_trace_headers()
            )
            try:
                resp = client.post(
                    endpoint,
                    json={
                        "message_id": row.message_id,
                        "correlation_id": row.correlation_id,
                        "trace_id": row.trace_id,
                        "traceparent": row.traceparent,
                        "source_service": source_service,
                        "target_service": row.target_service,
                        "event_type": row.event_type,
                        "business_key": row.business_key,
                        "payload": row.payload_json,
                    },
                    headers=headers,
                )
                if resp.status_code < 400:
                    row.status = "PUBLISHED"
                    row.published_at = _utc_now()
                    row.last_error = None
                    published += 1
                else:
                    row.last_error = f"HTTP_{resp.status_code}"
                    failed += 1
            except httpx.HTTPError as exc:
                row.last_error = f"{type(exc).__name__}: {exc}"
                failed += 1
        db.commit()
    return {"published": published, "failed": failed}
