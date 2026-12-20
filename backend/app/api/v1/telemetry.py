from dataclasses import asdict

from fastapi import APIRouter, Depends, Query, status

from backend.app.adapters.telemetry_store import SpanRecord, TelemetryStore
from backend.app.api.deps import get_default_org, get_telemetry_store
from backend.app.db.models import Organization
from backend.app.schemas.telemetry import SpanIngestBatch, SpanOut

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def ingest_spans(
    payload: SpanIngestBatch,
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> dict[str, int]:
    records = [
        SpanRecord(
            trace_id=span.trace_id,
            span_id=span.span_id,
            parent_span_id=span.parent_span_id,
            service_name=span.service_name,
            operation_name=span.operation_name,
            status_code=span.status_code,
            duration_ms=span.duration_ms,
            attributes=span.attributes,
            started_at=span.started_at,
        )
        for span in payload.spans
    ]
    accepted = store.write_spans(org.id, records)
    return {"accepted": accepted}


@router.get("/traces/{trace_id}", response_model=list[SpanOut])
def get_trace(
    trace_id: str,
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> list[SpanOut]:
    spans = store.get_trace_spans(org.id, trace_id)
    return [SpanOut(**asdict(s)) for s in spans]


@router.get("/spans", response_model=list[SpanOut])
def list_spans(
    service_name: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> list[SpanOut]:
    spans = store.list_recent_spans(org.id, service_name=service_name, limit=limit)
    return [SpanOut(**asdict(s)) for s in spans]
