from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.db.models import TelemetrySpan


@dataclass(frozen=True)
class SpanRecord:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service_name: str
    operation_name: str
    status_code: str
    duration_ms: float
    attributes: dict[str, Any]
    started_at: datetime


class TelemetryStore(Protocol):
    """Adapter boundary separating PulseTrace from Prometheus/Tempo/Loki or local storage."""

    def write_spans(self, organization_id: int, spans: list[SpanRecord]) -> int: ...

    def get_trace_spans(self, organization_id: int, trace_id: str) -> list[SpanRecord]: ...

    def list_recent_spans(
        self,
        organization_id: int,
        *,
        service_name: str | None = None,
        limit: int = 100,
    ) -> list[SpanRecord]: ...


class LocalTelemetryStore:
    """SQL-backed span summary store for local Dockerless verification and unit tests."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def write_spans(self, organization_id: int, spans: list[SpanRecord]) -> int:
        if not spans:
            return 0
        rows = [
            TelemetrySpan(
                organization_id=organization_id,
                trace_id=span.trace_id,
                span_id=span.span_id,
                parent_span_id=span.parent_span_id,
                service_name=span.service_name,
                operation_name=span.operation_name,
                status_code=span.status_code,
                duration_ms=span.duration_ms,
                attributes_json=span.attributes,
                started_at=span.started_at,
            )
            for span in spans
        ]
        self._db.add_all(rows)
        self._db.commit()
        return len(rows)

    def get_trace_spans(self, organization_id: int, trace_id: str) -> list[SpanRecord]:
        stmt = (
            select(TelemetrySpan)
            .where(
                TelemetrySpan.organization_id == organization_id,
                TelemetrySpan.trace_id == trace_id,
            )
            .order_by(TelemetrySpan.started_at, TelemetrySpan.id)
        )
        return [self._to_record(row) for row in self._db.scalars(stmt).all()]

    def list_recent_spans(
        self,
        organization_id: int,
        *,
        service_name: str | None = None,
        limit: int = 100,
    ) -> list[SpanRecord]:
        stmt = select(TelemetrySpan).where(TelemetrySpan.organization_id == organization_id)
        if service_name:
            stmt = stmt.where(TelemetrySpan.service_name == service_name)
        stmt = stmt.order_by(desc(TelemetrySpan.started_at), desc(TelemetrySpan.id)).limit(limit)
        return [self._to_record(row) for row in self._db.scalars(stmt).all()]

    @staticmethod
    def _to_record(row: TelemetrySpan) -> SpanRecord:
        return SpanRecord(
            trace_id=row.trace_id,
            span_id=row.span_id,
            parent_span_id=row.parent_span_id,
            service_name=row.service_name,
            operation_name=row.operation_name,
            status_code=row.status_code,
            duration_ms=row.duration_ms,
            attributes=dict(row.attributes_json or {}),
            started_at=row.started_at,
        )
