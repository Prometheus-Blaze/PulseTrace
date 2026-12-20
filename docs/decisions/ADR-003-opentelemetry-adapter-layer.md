# ADR-003: OpenTelemetry Standards & TelemetryStore Adapter Layer

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
High-volume telemetry belongs in specialized backends (Prometheus for metrics, Tempo for traces, Loki for logs), not relational tables. However, local environments without Docker cannot run Tempo/Loki/Prometheus, and Phase 9 requires observing external OTel-instrumented apps cleanly.

## Decision
Instrument services with official **OpenTelemetry SDKs** using W3C Trace Context (`traceparent`). Isolate all telemetry reads/writes in the backend behind the `TelemetryStore` protocol (`backend/app/adapters/telemetry_store.py`). Provide `LocalTelemetryStore` (compact span summaries for Dockerless dev/tests) in Phase 0/1 and add `CompositeOtelStore` (Prometheus + Tempo + Loki HTTP APIs) in Phase 2.

## Consequences
- Zero backend router or frontend code needs to change when switching from local mode to Prometheus/Tempo/Loki.
- External OTel applications integrate through the standard OTLP HTTP endpoint (`/v1/traces`) without app-specific hacks.
