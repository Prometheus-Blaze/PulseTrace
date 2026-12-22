import asyncio
import json
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.adapters.otlp_adapter import (
    parse_otlp_logs,
    parse_otlp_metrics,
    parse_otlp_traces,
)
from backend.app.adapters.telemetry_store import SpanRecord, TelemetryStore
from backend.app.api.deps import get_db, get_default_org, get_telemetry_store
from backend.app.core.config import get_settings
from backend.app.core.rbac import get_current_user
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.db.models import (
    Alert,
    FaultInjection,
    Incident,
    Organization,
    TelemetryLogRecord,
    TelemetryMetricSample,
    TelemetrySpan,
    User,
)
from backend.app.db.session import SessionLocal
from backend.app.schemas.telemetry import SpanIngestBatch, SpanOut

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


def _verify_ingest_token(request: Request) -> None:
    expected = get_settings().pulsetrace_ingest_token.strip()
    if not expected:
        return
    hdr_tok = request.headers.get("X-PulseTrace-Ingest-Token", "").strip()
    auth = request.headers.get("Authorization", "")
    bearer_tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if hdr_tok == expected or bearer_tok == expected:
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid ingest token required when PULSETRACE_INGEST_TOKEN is configured.",
    )


def _normalize_status(raw: str) -> str:
    up = raw.strip().upper()
    if up in {"ERROR", "STATUS_CODE_ERROR", "2"}:
        return "ERROR"
    return "OK"


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def ingest_spans(
    payload: SpanIngestBatch,
    request: Request,
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> dict[str, int]:
    _verify_ingest_token(request)
    batch_res = payload.resource_attributes or {}
    records: list[SpanRecord] = []
    for span in payload.spans:
        merged_res = {**batch_res, **(span.resource_attributes or {})}
        svc_name = (span.service_name or "").strip()
        if not svc_name or svc_name == "unknown_service":
            svc_name = str(
                merged_res.get("service.name")
                or span.attributes.get("service.name")
                or "external-service"
            )
        merged_attrs = dict(span.attributes or {})
        for k in (
            "service.namespace",
            "service.version",
            "deployment.environment",
            "telemetry.sdk.language",
        ):
            if k in merged_res and k not in merged_attrs:
                merged_attrs[k] = merged_res[k]
        if "service.name" not in merged_attrs:
            merged_attrs["service.name"] = svc_name

        records.append(
            SpanRecord(
                trace_id=span.trace_id,
                span_id=span.span_id,
                parent_span_id=span.parent_span_id,
                service_name=svc_name,
                operation_name=span.operation_name,
                status_code=_normalize_status(span.status_code),
                duration_ms=span.duration_ms,
                attributes=merged_attrs,
                started_at=span.started_at,
            )
        )
    accepted = store.write_spans(org.id, records)
    get_self_telemetry().record_telemetry_ingest(received=len(records), exported=accepted)
    return {"accepted": accepted}


@router.post("/otlp/v1/traces", status_code=status.HTTP_202_ACCEPTED)
async def ingest_otlp_traces(
    request: Request,
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> dict[str, Any]:
    """Conformant OTLP/HTTP trace receiver supporting JSON and Protobuf payloads."""
    _verify_ingest_token(request)
    raw_body = await request.body()
    content_type = request.headers.get("Content-Type", "application/json")
    records, fmt = parse_otlp_traces(
        content_type=content_type,
        raw_body=raw_body,
        max_bytes=get_settings().otlp_max_payload_bytes,
    )
    accepted = store.write_spans(org.id, records) if records else 0
    get_self_telemetry().record_telemetry_ingest(received=len(records), exported=accepted)
    return {"accepted": accepted, "format": fmt, "partialSuccess": {}}


@router.post("/otlp/v1/metrics", status_code=status.HTTP_202_ACCEPTED)
async def ingest_otlp_metrics(
    request: Request,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Conformant OTLP/HTTP metric receiver supporting counters, gauges, and histograms."""
    _verify_ingest_token(request)
    raw_body = await request.body()
    content_type = request.headers.get("Content-Type", "application/json")
    samples, fmt = parse_otlp_metrics(
        content_type=content_type,
        raw_body=raw_body,
        max_bytes=get_settings().otlp_max_payload_bytes,
    )
    for s in samples:
        db.add(
            TelemetryMetricSample(
                organization_id=org.id,
                service_name=s.service_name,
                metric_name=s.metric_name,
                metric_type=s.metric_type,
                unit=s.unit,
                value=s.value,
                sample_count=s.sample_count,
                attributes_json=s.attributes,
                resource_attributes_json=s.resource_attributes,
                recorded_at=s.recorded_at,
            )
        )
    if samples:
        db.commit()
    get_self_telemetry().record_telemetry_ingest(received=len(samples), exported=len(samples))
    return {"accepted": len(samples), "format": fmt, "partialSuccess": {}}


@router.post("/otlp/v1/logs", status_code=status.HTTP_202_ACCEPTED)
async def ingest_otlp_logs(
    request: Request,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Conformant OTLP/HTTP structured log receiver with trace/span correlation."""
    _verify_ingest_token(request)
    raw_body = await request.body()
    content_type = request.headers.get("Content-Type", "application/json")
    logs_in, fmt = parse_otlp_logs(
        content_type=content_type,
        raw_body=raw_body,
        max_bytes=get_settings().otlp_max_payload_bytes,
    )
    for lr in logs_in:
        db.add(
            TelemetryLogRecord(
                organization_id=org.id,
                trace_id=lr.trace_id,
                span_id=lr.span_id,
                service_name=lr.service_name,
                severity_text=lr.severity_text,
                severity_number=lr.severity_number,
                body=lr.body,
                attributes_json=lr.attributes,
                resource_attributes_json=lr.resource_attributes,
                observed_at=lr.observed_at,
            )
        )
    if logs_in:
        db.commit()
    get_self_telemetry().record_telemetry_ingest(received=len(logs_in), exported=len(logs_in))
    return {"accepted": len(logs_in), "format": fmt, "partialSuccess": {}}


@router.get("/otlp-metrics")
def list_otlp_metrics(
    service_name: str | None = Query(default=None, max_length=100),
    metric_name: str | None = Query(default=None, max_length=160),
    window_minutes: int = Query(default=60, ge=1, le=1440),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    since = datetime.now(UTC) - timedelta(minutes=window_minutes)
    stmt = select(TelemetryMetricSample).where(
        TelemetryMetricSample.organization_id == org.id,
        TelemetryMetricSample.recorded_at >= since,
    )
    if service_name:
        stmt = stmt.where(TelemetryMetricSample.service_name == service_name)
    if metric_name:
        stmt = stmt.where(TelemetryMetricSample.metric_name == metric_name)
    rows = db.scalars(stmt.order_by(desc(TelemetryMetricSample.recorded_at)).limit(limit)).all()
    return [
        {
            "id": r.id,
            "service_name": r.service_name,
            "metric_name": r.metric_name,
            "metric_type": r.metric_type,
            "unit": r.unit,
            "value": r.value,
            "sample_count": r.sample_count,
            "attributes": r.attributes_json,
            "recorded_at": r.recorded_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/logs")
def list_otlp_logs(
    service_name: str | None = Query(default=None, max_length=100),
    trace_id: str | None = Query(default=None, max_length=64),
    severity: str | None = Query(default=None, max_length=20),
    window_minutes: int = Query(default=60, ge=1, le=1440),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    since = datetime.now(UTC) - timedelta(minutes=window_minutes)
    stmt = select(TelemetryLogRecord).where(
        TelemetryLogRecord.organization_id == org.id,
        TelemetryLogRecord.observed_at >= since,
    )
    if service_name:
        stmt = stmt.where(TelemetryLogRecord.service_name == service_name)
    if trace_id:
        stmt = stmt.where(TelemetryLogRecord.trace_id == trace_id)
    if severity:
        stmt = stmt.where(TelemetryLogRecord.severity_text == severity.upper())
    rows = db.scalars(stmt.order_by(desc(TelemetryLogRecord.observed_at)).limit(limit)).all()
    return [
        {
            "id": r.id,
            "trace_id": r.trace_id,
            "span_id": r.span_id,
            "service_name": r.service_name,
            "severity_text": r.severity_text,
            "severity_number": r.severity_number,
            "body": r.body,
            "attributes": r.attributes_json,
            "observed_at": r.observed_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/traces/{trace_id}", response_model=list[SpanOut])
def get_trace(
    trace_id: str,
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> list[SpanOut]:
    spans = store.get_trace_spans(org.id, trace_id)
    return [SpanOut(**asdict(s)) for s in spans]


@router.get("/spans", response_model=list[SpanOut])
def list_spans(
    service_name: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> list[SpanOut]:
    spans = store.list_recent_spans(org.id, service_name=service_name, limit=limit)
    return [SpanOut(**asdict(s)) for s in spans]


@router.get("/metrics")
def get_telemetry_metrics(
    window_minutes: int = Query(default=15, ge=1, le=1440),
    bucket_seconds: int = Query(default=60, ge=10, le=3600),
    service_name: str | None = Query(default=None, max_length=100),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_telemetry_metrics(
        db,
        org.id,
        window_minutes=window_minutes,
        service_name=service_name,
        bucket_seconds=bucket_seconds,
    )


@router.get("/topology-metrics")
def get_topology_metrics(
    window_minutes: int = Query(default=15, ge=1, le=1440),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    metrics = compute_telemetry_metrics(db, org.id, window_minutes=window_minutes)
    since = datetime.now(UTC) - timedelta(minutes=window_minutes)
    spans = db.scalars(
        select(TelemetrySpan).where(
            TelemetrySpan.organization_id == org.id,
            TelemetrySpan.started_at >= since,
        )
    ).all()
    span_by_id = {s.span_id: s for s in spans}
    observed_edges: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"call_count": 0, "error_count": 0}
    )
    for sp in spans:
        if sp.parent_span_id and sp.parent_span_id in span_by_id:
            parent = span_by_id[sp.parent_span_id]
            if parent.service_name != sp.service_name:
                edge = observed_edges[(parent.service_name, sp.service_name)]
                edge["call_count"] += 1
                if sp.status_code.upper() == "ERROR":
                    edge["error_count"] += 1

    open_incidents = db.scalars(
        select(Incident).where(
            Incident.organization_id == org.id,
            Incident.status.notin_(["Resolved", "Closed"]),
        )
    ).all()
    inc_by_svc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for inc in open_incidents:
        inc_by_svc[inc.affected_service].append(
            {
                "incident_key": inc.incident_key,
                "severity": inc.severity,
                "status": inc.status,
                "title": inc.title,
            }
        )

    return {
        "window_minutes": window_minutes,
        "services": {s["service_name"]: s for s in metrics["services"]},
        "observed_edges": [
            {
                "source": src,
                "target": dst,
                "call_count": data["call_count"],
                "error_count": data["error_count"],
            }
            for (src, dst), data in sorted(observed_edges.items())
        ],
        "open_incidents_by_service": dict(inc_by_svc),
    }


@router.get("/stream")
async def stream_telemetry(
    window_minutes: int = Query(default=15, ge=1, le=240),
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
) -> StreamingResponse:
    """Server-Sent Events stream of live telemetry metrics, active faults, and open alerts."""
    org_id = org.id

    async def _event_gen():
        for _ in range(60):
            with SessionLocal() as db:
                metrics = compute_telemetry_metrics(db, org_id, window_minutes=window_minutes)
                active_faults = len(
                    db.scalars(
                        select(FaultInjection.id).where(
                            FaultInjection.organization_id == org_id,
                            FaultInjection.active.is_(True),
                        )
                    ).all()
                )
                open_alerts = len(
                    db.scalars(
                        select(Alert.id).where(
                            Alert.organization_id == org_id,
                            Alert.status.in_(["open", "acknowledged"]),
                        )
                    ).all()
                )
                open_incidents = len(
                    db.scalars(
                        select(Incident.id).where(
                            Incident.organization_id == org_id,
                            Incident.status.notin_(["Resolved", "Closed"]),
                        )
                    ).all()
                )
                payload = {
                    "metrics": metrics,
                    "active_faults": active_faults,
                    "open_alerts": open_alerts,
                    "open_incidents": open_incidents,
                }
            yield f"data: {json.dumps(payload)}\n\n"
            await asyncio.sleep(3.0)

    return StreamingResponse(_event_gen(), media_type="text/event-stream")
