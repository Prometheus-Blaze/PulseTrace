"""Official OTLP/HTTP JSON & Protobuf normalization adapters for Traces, Metrics, and Logs."""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

from backend.app.adapters.telemetry_store import SpanRecord


@dataclass(frozen=True)
class MetricSampleInput:
    service_name: str
    metric_name: str
    metric_type: str
    unit: str
    value: float
    sample_count: int | None
    attributes: dict[str, Any]
    resource_attributes: dict[str, Any]
    recorded_at: datetime


@dataclass(frozen=True)
class LogRecordInput:
    trace_id: str | None
    span_id: str | None
    service_name: str
    severity_text: str
    severity_number: int
    body: str
    attributes: dict[str, Any]
    resource_attributes: dict[str, Any]
    observed_at: datetime


def _ns_to_dt(raw_ns: Any) -> datetime:
    try:
        ns = int(raw_ns or 0)
    except (TypeError, ValueError):
        return datetime.now(UTC)
    if ns <= 0:
        return datetime.now(UTC)
    return datetime.fromtimestamp(ns / 1_000_000_000.0, tz=UTC)


def _decode_otlp_id(raw: Any, *, expected_bytes: int) -> str | None:
    """Normalize OTLP traceId/spanId from hex string, base64 JSON string, or raw bytes."""
    if raw is None or raw == "" or raw == b"":
        return None
    if isinstance(raw, (bytes, bytearray)):
        if all(b == 0 for b in raw):
            return None
        return bytes(raw).hex()
    s = str(raw).strip()
    if not s:
        return None
    expected_hex_len = expected_bytes * 2
    if len(s) == expected_hex_len and all(c in "0123456789abcdefABCDEF" for c in s):
        if set(s) == {"0"}:
            return None
        return s.lower()
    # Try standard protobuf-JSON base64 decoding
    try:
        decoded = base64.b64decode(s, validate=True)
        if len(decoded) == expected_bytes and not all(b == 0 for b in decoded):
            return decoded.hex()
    except (binascii.Error, ValueError):
        pass
    # Accept truncated hex fallback only for non-empty custom IDs up to max length
    if all(c in "0123456789abcdefABCDEF" for c in s):
        return s.lower()[:expected_hex_len]
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Invalid OTLP identifier encoding for expected {expected_bytes}-byte ID.",
    )


def _decode_any_value_json(val_obj: Any) -> Any:
    if not isinstance(val_obj, dict):
        return val_obj
    if "stringValue" in val_obj:
        return str(val_obj["stringValue"])
    if "intValue" in val_obj:
        try:
            return int(val_obj["intValue"])
        except (TypeError, ValueError):
            return str(val_obj["intValue"])
    if "doubleValue" in val_obj:
        return float(val_obj["doubleValue"])
    if "boolValue" in val_obj:
        return bool(val_obj["boolValue"])
    if "bytesValue" in val_obj:
        return str(val_obj["bytesValue"])
    if "arrayValue" in val_obj:
        vals = val_obj["arrayValue"].get("values", [])
        return [_decode_any_value_json(v) for v in vals]
    if "kvlistValue" in val_obj:
        return _otlp_json_attrs(val_obj["kvlistValue"].get("values", []))
    return None


def _otlp_json_attrs(attrs: Any) -> dict[str, Any]:
    if not isinstance(attrs, list):
        return {}
    out: dict[str, Any] = {}
    for item in attrs:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", "")).strip()
        if not key:
            continue
        if "value" in item:
            out[key] = _decode_any_value_json(item["value"])
    return out


def _decode_pb_any_value(val: Any) -> Any:
    kind = val.WhichOneof("value")
    if kind == "string_value":
        return val.string_value
    if kind == "int_value":
        return int(val.int_value)
    if kind == "double_value":
        return float(val.double_value)
    if kind == "bool_value":
        return bool(val.bool_value)
    if kind == "bytes_value":
        return val.bytes_value.hex()
    if kind == "array_value":
        return [_decode_pb_any_value(v) for v in val.array_value.values]
    if kind == "kvlist_value":
        return _otlp_pb_attrs(val.kvlist_value.values)
    return None


def _otlp_pb_attrs(kv_list: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kv in kv_list:
        if kv.key:
            out[kv.key] = _decode_pb_any_value(kv.value)
    return out


def _normalize_otlp_status(raw: Any) -> str:
    if isinstance(raw, int):
        return "ERROR" if raw == 2 else "OK"
    up = str(raw or "1").strip().upper()
    if up in {"2", "ERROR", "STATUS_CODE_ERROR"}:
        return "ERROR"
    return "OK"


def _normalize_span_kind(raw: Any) -> str:
    mapping = {
        0: "SPAN_KIND_UNSPECIFIED",
        1: "SPAN_KIND_INTERNAL",
        2: "SPAN_KIND_SERVER",
        3: "SPAN_KIND_CLIENT",
        4: "SPAN_KIND_PRODUCER",
        5: "SPAN_KIND_CONSUMER",
    }
    if isinstance(raw, int):
        return mapping.get(raw, "SPAN_KIND_INTERNAL")
    s = str(raw or "").strip()
    if s.isdigit():
        return mapping.get(int(s), "SPAN_KIND_INTERNAL")
    return s or "SPAN_KIND_INTERNAL"


def _normalize_severity(sev_num_raw: Any, sev_text_raw: Any) -> tuple[str, int]:
    num = 9
    if isinstance(sev_num_raw, int):
        num = sev_num_raw
    elif isinstance(sev_num_raw, str):
        if sev_num_raw.isdigit():
            num = int(sev_num_raw)
        else:
            up = sev_num_raw.upper()
            if "FATAL" in up:
                num = 21
            elif "ERROR" in up:
                num = 17
            elif "WARN" in up:
                num = 13
            elif "DEBUG" in up:
                num = 5
            elif "TRACE" in up:
                num = 1
    txt = str(sev_text_raw or "").strip().upper()
    if not txt:
        if num >= 21:
            txt = "FATAL"
        elif num >= 17:
            txt = "ERROR"
        elif num >= 13:
            txt = "WARN"
        elif num >= 9:
            txt = "INFO"
        else:
            txt = "DEBUG"
    return txt[:20], num


def _validate_content_and_size(content_type: str, body: bytes, max_bytes: int) -> str:
    if len(body) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"OTLP payload size {len(body)} exceeds maximum {max_bytes} bytes.",
        )
    ct = (content_type or "application/json").split(";")[0].strip().lower()
    if ct in {"application/json", ""}:
        return "json"
    if ct in {"application/x-protobuf", "application/protobuf"}:
        return "protobuf"
    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=(
            f"Unsupported OTLP Content-Type '{ct}'. "
            "Expected application/json or application/x-protobuf."
        ),
    )


def parse_otlp_traces(
    *, content_type: str, raw_body: bytes, max_bytes: int
) -> tuple[list[SpanRecord], str]:
    wire = _validate_content_and_size(content_type, raw_body, max_bytes)
    records: list[SpanRecord] = []

    if wire == "protobuf":
        pb_req = ExportTraceServiceRequest()
        try:
            pb_req.ParseFromString(raw_body)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid OTLP trace protobuf payload: {exc}",
            ) from exc
        if raw_body and not pb_req.resource_spans:
            # Verify raw bytes didn't contain arbitrary garbage ignored by lenient protobuf parser
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Malformed OTLP protobuf trace payload (empty resource_spans).",
            )
        for rs in pb_req.resource_spans:
            res_attrs = _otlp_pb_attrs(rs.resource.attributes)
            svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
            for ss in rs.scope_spans:
                for sp in ss.spans:
                    tid = _decode_otlp_id(sp.trace_id, expected_bytes=16)
                    sid = _decode_otlp_id(sp.span_id, expected_bytes=8)
                    if not tid or not sid:
                        continue
                    pid = _decode_otlp_id(sp.parent_span_id, expected_bytes=8)
                    dur_ms = max(
                        0.0, (sp.end_time_unix_nano - sp.start_time_unix_nano) / 1_000_000.0
                    )
                    sp_attrs = _otlp_pb_attrs(sp.attributes)
                    for k, v in res_attrs.items():
                        sp_attrs.setdefault(k, v)
                    sp_attrs["span.kind"] = _normalize_span_kind(sp.kind)
                    records.append(
                        SpanRecord(
                            trace_id=tid,
                            span_id=sid,
                            parent_span_id=pid,
                            service_name=svc_name,
                            operation_name=(sp.name or "otel.operation")[:160],
                            status_code=_normalize_otlp_status(sp.status.code),
                            duration_ms=round(dur_ms, 2),
                            attributes=sp_attrs,
                            started_at=_ns_to_dt(sp.start_time_unix_nano),
                        )
                    )
        return records, "otlp_protobuf_v1"

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed OTLP JSON payload: {exc}",
        ) from exc

    if (
        not isinstance(payload, dict)
        or "resourceSpans" not in payload
        or not isinstance(payload["resourceSpans"], list)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTLP JSON trace request must be an object containing array 'resourceSpans'.",
        )

    for res_span in payload["resourceSpans"]:
        if not isinstance(res_span, dict):
            continue
        res_attrs = _otlp_json_attrs(res_span.get("resource", {}).get("attributes", []))
        svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
        for scope_span in res_span.get("scopeSpans", []):
            if not isinstance(scope_span, dict):
                continue
            for sp in scope_span.get("spans", []):
                if not isinstance(sp, dict):
                    continue
                tid = _decode_otlp_id(sp.get("traceId"), expected_bytes=16)
                sid = _decode_otlp_id(sp.get("spanId"), expected_bytes=8)
                if not tid or not sid:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Each OTLP span requires valid non-empty traceId and spanId.",
                    )
                pid = _decode_otlp_id(sp.get("parentSpanId"), expected_bytes=8)
                start_ns = int(sp.get("startTimeUnixNano") or 0)
                end_ns = int(sp.get("endTimeUnixNano") or start_ns)
                dur_ms = max(0.0, (end_ns - start_ns) / 1_000_000.0)
                sp_attrs = _otlp_json_attrs(sp.get("attributes", []))
                for k, v in res_attrs.items():
                    sp_attrs.setdefault(k, v)
                if "kind" in sp:
                    sp_attrs["span.kind"] = _normalize_span_kind(sp.get("kind"))
                st_raw = (
                    sp.get("status", {}).get("code", 1) if isinstance(sp.get("status"), dict) else 1
                )
                records.append(
                    SpanRecord(
                        trace_id=tid,
                        span_id=sid,
                        parent_span_id=pid,
                        service_name=svc_name,
                        operation_name=str(sp.get("name") or "otel.operation")[:160],
                        status_code=_normalize_otlp_status(st_raw),
                        duration_ms=round(dur_ms, 2),
                        attributes=sp_attrs,
                        started_at=_ns_to_dt(start_ns),
                    )
                )
    return records, "otlp_json_v1"


def parse_otlp_metrics(
    *, content_type: str, raw_body: bytes, max_bytes: int
) -> tuple[list[MetricSampleInput], str]:
    wire = _validate_content_and_size(content_type, raw_body, max_bytes)
    samples: list[MetricSampleInput] = []

    if wire == "protobuf":
        pb_req = ExportMetricsServiceRequest()
        try:
            pb_req.ParseFromString(raw_body)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid OTLP metric protobuf payload: {exc}",
            ) from exc
        if raw_body and not pb_req.resource_metrics:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Malformed OTLP protobuf metrics payload (empty resource_metrics).",
            )
        for rm in pb_req.resource_metrics:
            res_attrs = _otlp_pb_attrs(rm.resource.attributes)
            svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
            for sm in rm.scope_metrics:
                for m in sm.metrics:
                    data_kind = m.WhichOneof("data")
                    unit = (m.unit or "1")[:40]
                    name = (m.name or "otel.metric")[:160]
                    if data_kind in {"gauge", "sum"}:
                        container = m.gauge if data_kind == "gauge" else m.sum
                        for dp in container.data_points:
                            val = (
                                float(dp.as_double)
                                if dp.WhichOneof("value") == "as_double"
                                else float(dp.as_int)
                            )
                            samples.append(
                                MetricSampleInput(
                                    service_name=svc_name,
                                    metric_name=name,
                                    metric_type=data_kind,
                                    unit=unit,
                                    value=round(val, 4),
                                    sample_count=None,
                                    attributes=_otlp_pb_attrs(dp.attributes),
                                    resource_attributes=res_attrs,
                                    recorded_at=_ns_to_dt(dp.time_unix_nano),
                                )
                            )
                    elif data_kind == "histogram":
                        for dp in m.histogram.data_points:
                            cnt = int(dp.count or 0)
                            val = (
                                float(dp.sum / cnt)
                                if (cnt > 0 and dp.HasField("sum"))
                                else float(dp.sum or 0.0)
                            )
                            samples.append(
                                MetricSampleInput(
                                    service_name=svc_name,
                                    metric_name=name,
                                    metric_type="histogram",
                                    unit=unit,
                                    value=round(val, 4),
                                    sample_count=cnt,
                                    attributes=_otlp_pb_attrs(dp.attributes),
                                    resource_attributes=res_attrs,
                                    recorded_at=_ns_to_dt(dp.time_unix_nano),
                                )
                            )
        return samples, "otlp_protobuf_v1"

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed OTLP JSON metrics payload: {exc}",
        ) from exc
    if (
        not isinstance(payload, dict)
        or "resourceMetrics" not in payload
        or not isinstance(payload["resourceMetrics"], list)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTLP JSON metric request must contain array 'resourceMetrics'.",
        )

    for rm in payload["resourceMetrics"]:
        if not isinstance(rm, dict):
            continue
        res_attrs = _otlp_json_attrs(rm.get("resource", {}).get("attributes", []))
        svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
        for sm in rm.get("scopeMetrics", []):
            for m in sm.get("metrics", []):
                name = str(m.get("name") or "otel.metric")[:160]
                unit = str(m.get("unit") or "1")[:40]
                for dtype in ("gauge", "sum"):
                    if dtype in m and isinstance(m[dtype], dict):
                        for dp in m[dtype].get("dataPoints", []):
                            val = float(
                                dp.get("asDouble") if "asDouble" in dp else dp.get("asInt", 0)
                            )
                            samples.append(
                                MetricSampleInput(
                                    service_name=svc_name,
                                    metric_name=name,
                                    metric_type=dtype,
                                    unit=unit,
                                    value=round(val, 4),
                                    sample_count=None,
                                    attributes=_otlp_json_attrs(dp.get("attributes", [])),
                                    resource_attributes=res_attrs,
                                    recorded_at=_ns_to_dt(dp.get("timeUnixNano")),
                                )
                            )
                if "histogram" in m and isinstance(m["histogram"], dict):
                    for dp in m["histogram"].get("dataPoints", []):
                        cnt = int(dp.get("count") or 0)
                        s_val = float(dp.get("sum") or 0.0)
                        avg_val = (s_val / cnt) if cnt > 0 else s_val
                        samples.append(
                            MetricSampleInput(
                                service_name=svc_name,
                                metric_name=name,
                                metric_type="histogram",
                                unit=unit,
                                value=round(avg_val, 4),
                                sample_count=cnt,
                                attributes=_otlp_json_attrs(dp.get("attributes", [])),
                                resource_attributes=res_attrs,
                                recorded_at=_ns_to_dt(dp.get("timeUnixNano")),
                            )
                        )
    return samples, "otlp_json_v1"


def parse_otlp_logs(
    *, content_type: str, raw_body: bytes, max_bytes: int
) -> tuple[list[LogRecordInput], str]:
    wire = _validate_content_and_size(content_type, raw_body, max_bytes)
    logs_out: list[LogRecordInput] = []

    if wire == "protobuf":
        pb_req = ExportLogsServiceRequest()
        try:
            pb_req.ParseFromString(raw_body)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid OTLP log protobuf payload: {exc}",
            ) from exc
        if raw_body and not pb_req.resource_logs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Malformed OTLP protobuf logs payload (empty resource_logs).",
            )
        for rl in pb_req.resource_logs:
            res_attrs = _otlp_pb_attrs(rl.resource.attributes)
            svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
            for sl in rl.scope_logs:
                for lr in sl.log_records:
                    sev_txt, sev_num = _normalize_severity(lr.severity_number, lr.severity_text)
                    body_val = _decode_pb_any_value(lr.body)
                    tid = _decode_otlp_id(lr.trace_id, expected_bytes=16)
                    sid = _decode_otlp_id(lr.span_id, expected_bytes=8)
                    logs_out.append(
                        LogRecordInput(
                            trace_id=tid,
                            span_id=sid,
                            service_name=svc_name,
                            severity_text=sev_txt,
                            severity_number=sev_num,
                            body=str(body_val or ""),
                            attributes=_otlp_pb_attrs(lr.attributes),
                            resource_attributes=res_attrs,
                            observed_at=_ns_to_dt(lr.time_unix_nano or lr.observed_time_unix_nano),
                        )
                    )
        return logs_out, "otlp_protobuf_v1"

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed OTLP JSON logs payload: {exc}",
        ) from exc
    if (
        not isinstance(payload, dict)
        or "resourceLogs" not in payload
        or not isinstance(payload["resourceLogs"], list)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTLP JSON logs request must contain array 'resourceLogs'.",
        )

    for rl in payload["resourceLogs"]:
        if not isinstance(rl, dict):
            continue
        res_attrs = _otlp_json_attrs(rl.get("resource", {}).get("attributes", []))
        svc_name = str(res_attrs.get("service.name") or "external-otel-service")[:100]
        for sl in rl.get("scopeLogs", []):
            for lr in sl.get("logRecords", []):
                sev_txt, sev_num = _normalize_severity(
                    lr.get("severityNumber"), lr.get("severityText")
                )
                body_val = _decode_any_value_json(lr.get("body"))
                tid = _decode_otlp_id(lr.get("traceId"), expected_bytes=16)
                sid = _decode_otlp_id(lr.get("spanId"), expected_bytes=8)
                logs_out.append(
                    LogRecordInput(
                        trace_id=tid,
                        span_id=sid,
                        service_name=svc_name,
                        severity_text=sev_txt,
                        severity_number=sev_num,
                        body=str(body_val or ""),
                        attributes=_otlp_json_attrs(lr.get("attributes", [])),
                        resource_attributes=res_attrs,
                        observed_at=_ns_to_dt(
                            lr.get("timeUnixNano") or lr.get("observedTimeUnixNano")
                        ),
                    )
                )
    return logs_out, "otlp_json_v1"
