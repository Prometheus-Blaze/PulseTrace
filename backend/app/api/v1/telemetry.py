import asyncio
import json
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.adapters.telemetry_store import SpanRecord, TelemetryStore
from backend.app.api.deps import get_db, get_default_org, get_telemetry_store
from backend.app.core.rbac import get_current_user
from backend.app.db.models import (
    Alert,
    FaultInjection,
    Incident,
    Organization,
    TelemetrySpan,
    User,
)
from backend.app.db.session import SessionLocal
from backend.app.schemas.telemetry import SpanIngestBatch, SpanOut

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


def _normalize_status(raw: str) -> str:
    up = raw.strip().upper()
    if up in {"ERROR", "STATUS_CODE_ERROR", "2"}:
        return "ERROR"
    return "OK"


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def ingest_spans(
    payload: SpanIngestBatch,
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> dict[str, int]:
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
    return {"accepted": accepted}


def _otlp_attrs_to_dict(attrs: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in attrs:
        key = str(item.get("key", ""))
        val_obj = item.get("value", {})
        if not key or not isinstance(val_obj, dict):
            continue
        for vtype in ("stringValue", "intValue", "doubleValue", "boolValue"):
            if vtype in val_obj:
                out[key] = val_obj[vtype]
                break
    return out


@router.post("/otlp/v1/traces", status_code=status.HTTP_202_ACCEPTED)
def ingest_otlp_json_traces(
    payload: dict[str, Any],
    org: Organization = Depends(get_default_org),
    store: TelemetryStore = Depends(get_telemetry_store),
) -> dict[str, Any]:
    """Standard OTLP/HTTP JSON trace receiver compatible with external OTel SDKs & Collector."""
    records: list[SpanRecord] = []
    for res_span in payload.get("resourceSpans", []):
        res_attrs = _otlp_attrs_to_dict(res_span.get("resource", {}).get("attributes", []))
        svc_name = str(res_attrs.get("service.name") or "external-otel-service")
        for scope_span in res_span.get("scopeSpans", []):
            for sp in scope_span.get("spans", []):
                start_ns = int(sp.get("startTimeUnixNano", 0))
                end_ns = int(sp.get("endTimeUnixNano", start_ns))
                dur_ms = max(0.0, (end_ns - start_ns) / 1_000_000.0)
                started_dt = (
                    datetime.fromtimestamp(start_ns / 1_000_000_000.0, tz=UTC)
                    if start_ns > 0
                    else datetime.now(UTC)
                )
                sp_attrs = _otlp_attrs_to_dict(sp.get("attributes", []))
                for k, v in res_attrs.items():
                    if k not in sp_attrs:
                        sp_attrs[k] = v
                st_code_raw = str(sp.get("status", {}).get("code", "1"))
                records.append(
                    SpanRecord(
                        trace_id=str(sp.get("traceId", ""))[:64],
                        span_id=str(sp.get("spanId", ""))[:32],
                        parent_span_id=str(sp["parentSpanId"])[:32]
                        if sp.get("parentSpanId")
                        else None,
                        service_name=svc_name,
                        operation_name=str(sp.get("name", "otel.operation"))[:160],
                        status_code=_normalize_status(st_code_raw),
                        duration_ms=round(dur_ms, 2),
                        attributes=sp_attrs,
                        started_at=started_dt,
                    )
                )
    accepted = store.write_spans(org.id, records) if records else 0
    return {"accepted": accepted, "format": "otlp_json_v1"}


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
