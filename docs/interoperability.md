# PulseTrace Enterprise — External OpenTelemetry Interoperability Guide

## Overview

PulseTrace Enterprise ingests distributed telemetry using standard OpenTelemetry conventions without requiring external applications to embed PulseTrace-specific code or hardcoded root-cause rules.

## Supported Ingestion Interfaces

| Endpoint | Format | Use Case |
|---|---|---|
| `POST /api/v1/telemetry/otlp/v1/traces` | Standard OTLP/HTTP JSON (`resourceSpans -> scopeSpans -> spans`) | OpenTelemetry Collector `otlphttp` JSON exporter and external instrumented services |
| `POST /api/v1/telemetry/ingest` | Compact PulseTrace span batch JSON with optional `resource_attributes` | Lightweight Python/HTTP exporters and local-sandbox services |

### Required & Recommended Resource Attributes

- **`service.name`** (required when span `service_name` is omitted; used to identify nodes automatically in Observability, Anomaly Detection, Topology, RCA, and PulseQL)
- `service.namespace`, `service.version`, `deployment.environment`, `telemetry.sdk.language` (automatically preserved on stored span attributes)
- **W3C Trace Context:** Propagate `traceparent` headers across upstream/downstream calls so `traceId`, `spanId`, and `parentSpanId` preserve trace trees for self-time RCA attribution and Topology edge discovery.

## Connecting the Official OpenTelemetry Demo (Docker / OTel Collector)

When running on a host with Docker Desktop / Docker Engine (>= 16 GB RAM recommended for the full official OTel Demo), point the OTel Collector's `otlphttp` exporter to PulseTrace:

```yaml
exporters:
  otlphttp/pulsetrace:
    traces_endpoint: "http://host.docker.internal:8000/api/v1/telemetry/otlp/v1/traces"
    encoding: json

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/pulsetrace]
```

> **Local Environment Verification Scope Note:** Because Docker Engine is not installed on this local Windows 11 development workstation, the full multi-container upstream OpenTelemetry Demo deployment is documented above and verified structurally rather than booted via `docker compose`. Portable local verification is runtime-proven using `scripts/external_otel_producer.py`.

## Standalone Verification Script (`scripts/external_otel_producer.py`)

```powershell
# Normal baseline external traces
.\.venv\Scripts\python.exe scripts\external_otel_producer.py --count 4

# Degraded downstream trace tree (detected automatically with zero app-specific RCA rules)
.\.venv\Scripts\python.exe scripts\external_otel_producer.py --count 4 --degraded
```

## Troubleshooting

- **`external-otel-service` appears instead of real name:** Ensure `resource.attributes` contains `{"key": "service.name", "value": {"stringValue": "<your-service>"}}`.
- **Flat spans without edges:** Verify callers pass the active `spanId` as child `parentSpanId` via standard W3C `traceparent` propagation.
- **No anomaly triggered:** Statistical detection suppresses single isolated outlier traces (`min_independent_traces = 2`); emit >= 3 traces with >= 2 independent degraded traces.
