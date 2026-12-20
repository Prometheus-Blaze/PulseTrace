# Telemetry & OpenTelemetry Strategy

## Standards-First Design
PulseTrace adopts **OpenTelemetry** (`opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`) and **W3C Trace Context** (`traceparent` / `tracestate`) across all services.

## Local Mode vs Docker Observability Mode

| Concern | Local Mode (`TELEMETRY_MODE=local`) | Docker Mode (`TELEMETRY_MODE=otlp`) |
| --- | --- | --- |
| Trace propagation | Real W3C `traceparent` HTTP header injected by OpenTelemetry SDK `propagate.inject` and extracted via `propagate.extract` | Identical |
| Span export | Optional OTLP HTTP exporter disabled when endpoint unset; compact span summaries sent to PulseTrace `/api/v1/telemetry/ingest` | OTLP HTTP exporter → OpenTelemetry Collector `:4318` → Grafana Tempo |
| Metrics | Derived from recorded span summaries & DB events (no fake values) | OTel Collector → Prometheus scrape |
| Logs | Structured JSON to stdout with `trace_id`, `span_id`, `service`, `correlation_id` | Shipped to Grafana Loki via Collector |
| Backend query path | `LocalTelemetryStore` | `CompositeTelemetryStore` (Prometheus + Tempo + Loki HTTP APIs) |

## Why We Use the HTTP OTLP Exporter First
We intentionally chose `opentelemetry-exporter-otlp-proto-http` over gRPC for Phase 0/1 to avoid heavy `grpcio` native binaries on constrained hosts while preserving full OTLP protocol compatibility with the OpenTelemetry Collector.

## External Portability (Phase 9)
Because trace propagation uses standard W3C headers and ingestion targets OTLP + adapter interfaces, PulseTrace can ingest traces, metrics, and logs from the official OpenTelemetry Demo without modifying the demo's business logic.
