"""Append-only, SHA-256 hash-chained audit service with tamper detection."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, event, select
from sqlalchemy.orm import Session

from backend.app.db.base import utc_now
from backend.app.db.models import AuditEvent

GENESIS_AUDIT_HASH = "0" * 64
_AUDIT_CHAIN_LOCK = threading.Lock()


def _norm_utc_iso(dt: datetime | None) -> str:
    actual = dt or utc_now()
    if actual.tzinfo is None:
        actual = actual.replace(tzinfo=UTC)
    else:
        actual = actual.astimezone(UTC)
    # Normalize to microseconds so SQLite naive and PostgreSQL tz-aware hashes match identically
    return actual.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def compute_audit_event_hash(
    *,
    sequence_no: int,
    organization_id: int | None,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    request_id: str | None,
    details_json: dict[str, Any] | None,
    occurred_at: datetime,
    prev_hash: str,
) -> str:
    """Compute canonical SHA-256 digest binding this event to the prior chain link."""
    canonical_details = json.dumps(details_json or {}, sort_keys=True, separators=(",", ":"))
    payload = "|".join(
        [
            str(sequence_no),
            "" if organization_id is None else str(organization_id),
            actor_type,
            actor_id,
            action,
            resource_type,
            resource_id,
            request_id or "",
            canonical_details,
            _norm_utc_iso(occurred_at),
            prev_hash,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@event.listens_for(Session, "before_flush")
def _chain_new_audit_events(session: Session, _flush_context: Any, _instances: Any) -> None:
    new_audits = [obj for obj in session.new if isinstance(obj, AuditEvent) and not obj.event_hash]
    if not new_audits:
        return

    with _AUDIT_CHAIN_LOCK:
        with session.no_autoflush:
            last_row = session.execute(
                select(AuditEvent.sequence_no, AuditEvent.event_hash)
                .order_by(desc(AuditEvent.sequence_no), desc(AuditEvent.id))
                .limit(1)
            ).first()
        if last_row and last_row[1]:
            cur_seq = int(last_row[0] or 0)
            cur_hash = str(last_row[1])
        else:
            max_id = 0
            with session.no_autoflush:
                cnt_row = session.execute(
                    select(AuditEvent.id).order_by(desc(AuditEvent.id)).limit(1)
                ).first()
                if cnt_row:
                    max_id = int(cnt_row[0])
            cur_seq = max_id
            cur_hash = GENESIS_AUDIT_HASH

        for ev in new_audits:
            cur_seq += 1
            if ev.occurred_at is None:
                ev.occurred_at = utc_now()
            ev.sequence_no = cur_seq
            ev.prev_hash = cur_hash
            ev.event_hash = compute_audit_event_hash(
                sequence_no=cur_seq,
                organization_id=ev.organization_id,
                actor_type=ev.actor_type,
                actor_id=ev.actor_id,
                action=ev.action,
                resource_type=ev.resource_type,
                resource_id=ev.resource_id,
                request_id=ev.request_id,
                details_json=ev.details_json,
                occurred_at=ev.occurred_at,
                prev_hash=cur_hash,
            )
            cur_hash = ev.event_hash


@event.listens_for(AuditEvent, "before_update")
def _forbid_audit_update(_mapper: Any, _connection: Any, _target: AuditEvent) -> None:
    raise RuntimeError("AuditEvent is strictly append-only; ORM updates are forbidden.")


@event.listens_for(AuditEvent, "before_delete")
def _forbid_audit_delete(_mapper: Any, _connection: Any, _target: AuditEvent) -> None:
    raise RuntimeError("AuditEvent is strictly append-only; ORM deletions are forbidden.")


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
    event_row = AuditEvent(
        organization_id=organization_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        details_json=details or {},
        occurred_at=utc_now(),
    )
    db.add(event_row)
    return event_row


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


def verify_audit_chain(
    db: Session,
    *,
    organization_id: int | None = None,
) -> dict[str, Any]:
    """Verify cryptographic SHA-256 continuity across chained audit records."""
    stmt = select(AuditEvent).order_by(AuditEvent.sequence_no, AuditEvent.id)
    rows = list(db.scalars(stmt).all())

    chained_rows = [r for r in rows if r.event_hash]
    legacy_unchained = len(rows) - len(chained_rows)
    broken_id: int | None = None
    broken_reason: str | None = None
    prev = GENESIS_AUDIT_HASH
    prev_seq = 0

    for row in chained_rows:
        if prev_seq > 0 and row.prev_hash != prev:
            broken_id = row.id
            broken_reason = "prev_hash_mismatch"
            break
        expected = compute_audit_event_hash(
            sequence_no=row.sequence_no,
            organization_id=row.organization_id,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            request_id=row.request_id,
            details_json=row.details_json,
            occurred_at=row.occurred_at,
            prev_hash=row.prev_hash,
        )
        if row.event_hash != expected:
            broken_id = row.id
            broken_reason = "event_hash_tampered"
            break
        prev = row.event_hash
        prev_seq = row.sequence_no

    org_count = (
        sum(1 for r in rows if r.organization_id == organization_id)
        if organization_id is not None
        else len(rows)
    )
    return {
        "verified": broken_id is None,
        "total_events_in_chain": len(rows),
        "organization_events": org_count,
        "chained_events": len(chained_rows),
        "legacy_unchained_events": legacy_unchained,
        "latest_sequence_no": prev_seq,
        "latest_hash": prev if chained_rows else None,
        "broken_event_id": broken_id,
        "broken_reason": broken_reason,
        "storage_notice": (
            "Application-level SHA-256 hash chaining detects row tampering across app writes; "
            "production deployments should also replicate audit events to external WORM storage."
        ),
    }


def export_audit_ndjson(
    db: Session,
    *,
    organization_id: int,
) -> tuple[str, dict[str, Any]]:
    """Export org audit events as NDJSON accompanied by SHA-256 chain manifest."""
    import json as _json

    stmt = (
        select(AuditEvent)
        .where(AuditEvent.organization_id == organization_id)
        .order_by(AuditEvent.sequence_no, AuditEvent.id)
    )
    rows = list(db.scalars(stmt).all())
    lines = []
    for r in rows:
        lines.append(
            _json.dumps(
                {
                    "id": r.id,
                    "sequence_no": r.sequence_no,
                    "organization_id": r.organization_id,
                    "actor_type": r.actor_type,
                    "actor_id": r.actor_id,
                    "action": r.action,
                    "resource_type": r.resource_type,
                    "resource_id": r.resource_id,
                    "request_id": r.request_id,
                    "details_json": r.details_json,
                    "occurred_at": r.occurred_at.isoformat() if r.occurred_at else None,
                    "prev_hash": r.prev_hash,
                    "event_hash": r.event_hash,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    ndjson = "\n".join(lines) + ("\n" if lines else "")
    verify = verify_audit_chain(db, organization_id=organization_id)
    manifest = {
        "exported_count": len(rows),
        "chain_verified": verify["verified"],
        "latest_sequence_no": verify["latest_sequence_no"],
        "latest_hash": verify["latest_hash"],
        "payload_sha256": hashlib.sha256(ndjson.encode("utf-8")).hexdigest(),
    }
    return ndjson, manifest
