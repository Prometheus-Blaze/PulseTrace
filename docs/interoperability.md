# PulseTrace Enterprise — External OpenTelemetry Interoperability Guide

## Overview

PulseTrace Enterprise ingests external telemetry across **Traces**, **Metrics**, and **Logs** using official OpenTelemetry Protocol (OTLP/HTTP v1.x) wire conventions. External applications require **no** PulseTrace-specific client libraries and **no** application-specific hardcoded RCA rules.

---

## Supported OTLP Ingestion Endpoints & Formats

| Signal | Endpoint | Wire Formats Supported | Stored Backend Table |
|---|---|---|---|
| **Traces** | `POST /api/v1/telemetry/otlp/v1/traces` | `application/x-protobuf` (`ExportTraceServiceRequest`) & `application/json` | `telemetry_spans` |
| **Metrics** | `POST /api/v1/telemetry/otlp/v1/metrics` | `application/x-protobuf` (`ExportMetricsServiceRequest`) & `application/json` (`gauge`, `sum`, `histogram`) | `telemetry_metric_samples` |
| **Logs** | `POST /api/v1/telemetry/otlp/v1/logs` | `application/x-protobuf` (`ExportLogsServiceRequest`) & `application/json` | `telemetry_log_records` |
| **Compact Spans** | `POST /api/v1/telemetry/ingest` | PulseTrace span batch JSON (`resource_attributes`) | `telemetry_spans` |

### Protocol Conformance & Security Controls
- **ID Encodings:** Trace IDs (`16` bytes) and Span IDs (`8` bytes) accept lowercase hex strings (`32`/`16` chars), raw Protobuf bytes, and standard base64-encoded Protobuf-JSON bytes.
- **Enums & Timestamps:** Accepts integer and string enum representations (`SPAN_KIND_SERVER` / `2`, `STATUS_CODE_ERROR` / `2`, `SEVERITY_NUMBER_ERROR` / `17`) and Unix nanosecond timestamps (`startTimeUnixNano`, `endTimeUnixNano`, `timeUnixNano`). Unknown forward-compatible JSON fields are ignored safely.
- **Payload & Media Limits:** Maximum request size defaults to `5 MiB` (`OTLP_MAX_PAYLOAD_BYTES`, `HTTP 413` on overflow). Unsupported `Content-Type` returns `HTTP 415`; malformed JSON/Protobuf returns `HTTP 400`.
- **Optional Ingest Auth:** Set `PULSETRACE_INGEST_TOKEN` in control-plane config to require `X-PulseTrace-Ingest-Token` or `Authorization: Bearer <token>` on all ingestion routes (`HTTP 401` when missing).

---

## Official SDK Onboarding (Python Example)

Any application instrumented with `opentelemetry-sdk` + `opentelemetry-exporter-otlp-proto-http` can send all three signals natively without internal PulseTrace code (see reference implementation in [independent_otel_app.py](file:///C:/Users/adity/Desktop/AADI/PROJECTS/PulseTrace/scripts/independent_otel_app.py)):

```python
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.sdk.resources import Resource

resource = Resource.create({"service.name": "ext-catalog-api", "service.version": "1.2.0"})
trace_exp = OTLPSpanExporter(endpoint="http://127.0.0.1:8000/api/v1/telemetry/otlp/v1/traces")
metric_exp = OTLPMetricExporter(endpoint="http://127.0.0.1:8000/api/v1/telemetry/otlp/v1/metrics")
log_exp = OTLPLogExporter(endpoint="http://127.0.0.1:8000/api/v1/telemetry/otlp/v1/logs")
```

Run directly against a local PulseTrace backend:
```powershell
.\.venv\Scripts\python.exe scripts\independent_otel_app.py --service ext-catalog-api --count 4 --degraded
```

---

## OpenTelemetry Collector Configuration

An OpenTelemetry Collector forwarding upstream OpenTelemetry Demo services to PulseTrace can use either Protobuf or JSON `otlphttp` exporters (`infra/otel/otel-collector-config.yaml` & `infra/docker/docker-compose.otel-demo.yml`):

```yaml
exporters:
  otlphttp/pulsetrace:
    traces_endpoint: "http://pulsetrace-backend:8000/api/v1/telemetry/otlp/v1/traces"
    metrics_endpoint: "http://pulsetrace-backend:8000/api/v1/telemetry/otlp/v1/metrics"
    logs_endpoint: "http://pulsetrace-backend:8000/api/v1/telemetry/otlp/v1/logs"

service:
  pipelines:
    traces:  { receivers: [otlp], processors: [batch], exporters: [otlphttp/pulsetrace] }
    metrics: { receivers: [otlp], processors: [batch], exporters: [otlphttp/pulsetrace] }
    logs:    { receivers: [otlp], processors: [batch], exporters: [otlphttp/pulsetrace] }
```

---

## Verification Scope Status

| External Integration Check | Runtime Status | Evidence |
|---|---|---|
| **Official Python OTel SDK (`OTLPSpanExporter`, `OTLPMetricExporter`, `OTLPLogExporter`)** | **Runtime-Verified Locally** | `test_independent_official_opentelemetry_sdk_end_to_end` sends real Protobuf HTTP requests to uvicorn and confirms generic anomaly detection & trace-correlated logs |
| **OTLP JSON Hex/Base64/Enums/Error Bounds** | **Runtime-Verified Locally** | `test_otlp_json_conformance_hex_base64_enums_unknown_fields_and_errors` |
| **Upstream Full OTel Demo Container Fleet** | **Documented / Prepared Profile (`docker-compose.otel-demo.yml`)** | Not executed locally because Docker Desktop is absent on this 8 GB Windows host |
